from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Min, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .ai import (
    build_history_profile,
    build_manual_profile,
    build_trek_insight,
    describe_profile,
    detect_assistant_intent,
    enhance_trek_cards,
    has_profile_preferences,
    merge_profiles,
    parse_message_profile,
)
from .forms import AIPlannerForm, BookingForm, LoginForm, RegisterForm, TrekFilterForm
from .models import Booking, Company, Group, Participant, State, Trek, TrekDate


def get_trek_availability_map(trek_ids):
    if not trek_ids:
        return {}

    today = timezone.localdate()
    availability_map = {
        trek_id: {
            "total_capacity": 0,
            "total_booked": 0,
            "departure_count": 0,
            "next_departure": None,
        }
        for trek_id in trek_ids
    }

    departure_rows = (
        TrekDate.objects.filter(trek_id__in=trek_ids)
        .values("trek_id")
        .annotate(
            total_capacity=Coalesce(Sum("max_group_size"), Value(0)),
            departure_count=Count("id"),
        )
    )
    for row in departure_rows:
        availability_map[row["trek_id"]]["total_capacity"] = row["total_capacity"]
        availability_map[row["trek_id"]]["departure_count"] = row["departure_count"]

    booked_rows = (
        Booking.objects.filter(trek_id__in=trek_ids)
        .values("trek_id")
        .annotate(total_booked=Coalesce(Sum("num_people"), Value(0)))
    )
    for row in booked_rows:
        availability_map[row["trek_id"]]["total_booked"] = row["total_booked"]

    next_departures = (
        TrekDate.objects.filter(trek_id__in=trek_ids, date__gte=today)
        .values("trek_id")
        .annotate(next_departure=Min("date"))
    )
    for row in next_departures:
        availability_map[row["trek_id"]]["next_departure"] = row["next_departure"]

    return availability_map


def build_trek_cards(treks):
    trek_list = list(treks)
    stats_map = get_trek_availability_map([trek.id for trek in trek_list])
    cards = []

    for trek in trek_list:
        stats = stats_map.get(
            trek.id,
            {
                "total_capacity": 0,
                "total_booked": 0,
                "departure_count": 0,
                "next_departure": None,
            },
        )
        seats_left = max(stats["total_capacity"] - stats["total_booked"], 0)
        fill_rate = 0
        if stats["total_capacity"]:
            fill_rate = round((stats["total_booked"] / stats["total_capacity"]) * 100)

        cards.append(
            {
                "trek": trek,
                "total_capacity": stats["total_capacity"],
                "total_booked": stats["total_booked"],
                "departure_count": stats["departure_count"],
                "next_departure": stats["next_departure"],
                "seats_left": seats_left,
                "fill_rate": fill_rate,
                "is_almost_full": stats["total_capacity"] > 0 and seats_left <= 3,
            }
        )

    return cards


def get_departure_cards(trek):
    departures = list(trek.trekdate_set.order_by("date"))
    booked_map = {
        row["group__date"]: row["booked_seats"]
        for row in Booking.objects.filter(
            trek=trek,
            group__date__in=[departure.date for departure in departures],
        )
        .values("group__date")
        .annotate(booked_seats=Coalesce(Sum("num_people"), Value(0)))
    }

    departure_cards = []
    for departure in departures:
        booked_seats = booked_map.get(departure.date, 0)
        seats_left = max(departure.max_group_size - booked_seats, 0)
        departure_cards.append(
            {
                "departure": departure,
                "booked_seats": booked_seats,
                "seats_left": seats_left,
                "is_full": seats_left <= 0,
            }
        )

    return departure_cards


def sort_trek_cards(trek_cards, sort_option):
    far_future = timezone.localdate() + timedelta(days=3650)

    if sort_option == "price_low":
        trek_cards.sort(key=lambda item: (item["trek"].price, item["trek"].name))
    elif sort_option == "price_high":
        trek_cards.sort(key=lambda item: (-item["trek"].price, item["trek"].name))
    elif sort_option == "altitude_high":
        trek_cards.sort(key=lambda item: (-item["trek"].altitude, item["trek"].name))
    elif sort_option == "soonest":
        trek_cards.sort(
            key=lambda item: (
                item["next_departure"] is None,
                item["next_departure"] or far_future,
                item["trek"].name,
            )
        )
    else:
        trek_cards.sort(
            key=lambda item: (
                item["next_departure"] is None,
                item["next_departure"] or far_future,
                -item["fill_rate"],
                item["trek"].price,
            )
        )

    return trek_cards


def serialize_assistant_trek(card):
    return {
        "name": card["trek"].name,
        "url": reverse("trek_detail", args=[card["trek"].id]),
        "reason": card.get("ai_primary_reason")
        or "Balanced option across availability, difficulty, and price.",
        "meta": (
            f"{card['trek'].company.state.name} / Rs {card['trek'].price} / "
            f"{card['trek'].duration}"
        ),
    }


def get_user_history_profile(user):
    if not user.is_authenticated or getattr(user, "role", None) != "trekker":
        return {}

    bookings = list(
        Booking.objects.filter(user=user).select_related("trek__company__state", "group")
    )
    return build_history_profile(bookings)


def home(request):
    # Get current month and year
    today = timezone.localdate()
    current_month = today.month
    current_year = today.year

    # Get states that have treks with upcoming departures in the current month
    featured_states = State.objects.filter(
        company__trek__trekdate__date__month=current_month,
        company__trek__trekdate__date__year=current_year,
        company__trek__trekdate__date__gte=today
    ).annotate(
        company_count=Count("company", distinct=True),
        trek_count=Count("company__trek", distinct=True),
    ).distinct()[:4]

    featured_treks = build_trek_cards(
        Trek.objects.select_related("company__state").all()
    )
    sort_trek_cards(featured_treks, "soonest")

    context = {
        "filter_form": TrekFilterForm(initial={"sort": "recommended"}),
        "featured_states": featured_states,
        "featured_treks": featured_treks[:6],
        "platform_stats": {
            "states": State.objects.count(),
            "companies": Company.objects.count(),
            "treks": Trek.objects.count(),
            "departures": TrekDate.objects.filter(date__gte=timezone.localdate()).count(),
        },
    }
    return render(request, "home.html", context)


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your account is ready. Please log in to start exploring treks.")
        return redirect("login")

    return render(request, "register.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    form = LoginForm(request, data=request.POST or None)
    next_url = request.GET.get("next") or request.POST.get("next")

    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        messages.success(request, "Welcome back. Your dashboard is ready.")
        return redirect(next_url or "dashboard")

    return render(request, "login.html", {"form": form, "next": next_url})


@login_required
def logout_view(request):
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect("home")


@login_required
def user_dashboard(request):
    today = timezone.localdate()
    all_bookings = list(
        Booking.objects.filter(user=request.user)
        .select_related("trek__company__state", "group")
        .order_by("group__date", "-id")
    )
    
    # Filter out cancelled bookings for statistics
    active_bookings = [booking for booking in all_bookings if booking.status != "cancelled"]

    is_company_user = request.user.role == "company"

    if is_company_user:
        spotlight_treks = build_trek_cards(
            Trek.objects.select_related("company__state").all()
        )[:3]
        context = {
            "is_company_user": True,
            "stats": {
                "treks": Trek.objects.count(),
                "departures": TrekDate.objects.filter(date__gte=today).count(),
                "bookings": Booking.objects.count(),
                "states": State.objects.count(),
            },
            "state_insights": State.objects.annotate(
                company_count=Count("company", distinct=True),
                trek_count=Count("company__trek", distinct=True),
            )[:4],
            "recommendations": spotlight_treks,
        }
    else:
        booked_trek_ids = [booking.trek_id for booking in active_bookings]
        recommendation_profile = build_history_profile(active_bookings) or {
            "experience": "beginner",
            "goal": "balanced",
            "source": "starter",
        }
        recommendation_cards = build_trek_cards(
            Trek.objects.select_related("company__state")
            .exclude(id__in=booked_trek_ids)
            .all()
        )
        recommendations = enhance_trek_cards(
            recommendation_cards,
            recommendation_profile,
        )

        context = {
            "is_company_user": False,
            "stats": {
                "bookings": len(active_bookings),
                "trekkers": sum(booking.num_people for booking in active_bookings),
                "upcoming": sum(
                    1
                    for booking in active_bookings
                    if booking.departure_date and booking.departure_date >= today
                ),
                "spend": sum(booking.total_price for booking in active_bookings),
            },
            "bookings": all_bookings[:4],  # Keep recent bookings including cancelled ones
            "recommendations": recommendations[:3],
            "profile_summary": describe_profile(recommendation_profile),
        }

    return render(request, "dashboard.html", context)


@login_required
def my_bookings(request):
    bookings = Booking.objects.filter(user=request.user).select_related(
        "trek__company__state",
        "group",
    ).prefetch_related("participant_set")
    return render(request, "my_bookings.html", {"bookings": bookings})


@login_required
def cancel_booking(request, booking_id):
    booking = get_object_or_404(Booking, id=booking_id, user=request.user)
    
    if booking.status == "cancelled":
        messages.warning(request, "This booking is already cancelled.")
        return redirect("my_bookings")
    
    if request.method == "POST":
        booking.status = "cancelled"
        booking.save()
        messages.success(request, f"Your booking for {booking.trek.name} has been cancelled.")
        return redirect("my_bookings")
    
    return render(request, "cancel_booking.html", {"booking": booking})


@login_required
def book_trek(request, trek_id):
    trek = get_object_or_404(Trek.objects.select_related("company__state"), id=trek_id)

    if request.user.role != "trekker":
        messages.warning(request, "Bookings are available for trekker accounts only.")
        return redirect("dashboard")

    if not trek.trekdate_set.exists():
        messages.warning(request, "This trek does not have any live departures yet.")
        return redirect("trek_detail", trek_id=trek.id)

    form = BookingForm(request.POST or None, trek=trek)
    departure_cards = get_departure_cards(trek)

    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            trek_date = TrekDate.objects.select_for_update().get(
                pk=form.cleaned_data["trek_date"].pk
            )
            num_people = form.cleaned_data["num_people"]
            booked_seats = Booking.objects.filter(
                trek=trek,
                group__date=trek_date.date,
            ).aggregate(total=Coalesce(Sum("num_people"), Value(0)))["total"]

            if booked_seats + num_people > trek_date.max_group_size:
                seats_left = max(trek_date.max_group_size - booked_seats, 0)
                form.add_error(
                    "trek_date",
                    f"Only {seats_left} seat{'s' if seats_left != 1 else ''} left for this departure.",
                )
            else:
                group = Group.objects.filter(trek=trek, date=trek_date.date).first()
                if group is None:
                    group = Group.objects.create(
                        trek=trek,
                        date=trek_date.date,
                        max_size=trek_date.max_group_size,
                    )
                elif group.max_size != trek_date.max_group_size:
                    group.max_size = trek_date.max_group_size
                    group.save(update_fields=["max_size"])

                booking = Booking.objects.create(
                    user=request.user,
                    trek=trek,
                    group=group,
                    num_people=num_people,
                    booking_type=form.cleaned_data["booking_type"],
                    status="confirmed",
                )

                # Create participants for group bookings
                if form.cleaned_data["booking_type"] == "group":
                    for i in range(num_people):
                        name_key = f'participant_name_{i}'
                        email_key = f'participant_email_{i}'
                        phone_key = f'participant_phone_{i}'
                        if name_key in form.cleaned_data:
                            Participant.objects.create(
                                booking=booking,
                                name=form.cleaned_data[name_key],
                                email=form.cleaned_data.get(email_key, ''),
                                phone=form.cleaned_data.get(phone_key, ''),
                            )

                messages.success(
                    request,
                    f"Your booking for {trek.name} is confirmed for {num_people} trekker{'s' if num_people != 1 else ''}.",
                )
                return redirect("my_bookings")

        departure_cards = get_departure_cards(trek)

    return render(
        request,
        "book_trek.html",
        {
            "trek": trek,
            "form": form,
            "departure_cards": departure_cards,
        },
    )


def trekker_dashboard(request):
    return redirect("dashboard")


def company_dashboard(request):
    return redirect("dashboard")


def state_list(request):
    states = State.objects.annotate(
        company_count=Count("company", distinct=True),
        trek_count=Count("company__trek", distinct=True),
    )
    return render(request, "states.html", {"states": states})


def company_list(request, state_id):
    state = get_object_or_404(State, id=state_id)
    companies = Company.objects.filter(state=state).annotate(
        trek_count=Count("trek", distinct=True)
    )
    return render(
        request,
        "companies.html",
        {
            "state": state,
            "companies": companies,
        },
    )


def trek_list(request, company_id=None):
    selected_company = None
    treks = Trek.objects.select_related("company__state").all()

    if company_id is not None:
        selected_company = get_object_or_404(Company.objects.select_related("state"), id=company_id)
        treks = treks.filter(company=selected_company)

    form = TrekFilterForm(request.GET or None)
    planner_form = AIPlannerForm(request.GET or None)
    sort_option = "recommended"
    planner_profile = {}
    planner_active = False

    if form.is_valid():
        state = form.cleaned_data.get("state")
        trek_name = form.cleaned_data.get("trek")
        difficulty = form.cleaned_data.get("difficulty")
        max_price = form.cleaned_data.get("max_price")
        sort_option = form.cleaned_data.get("sort") or "recommended"

        if state:
            treks = treks.filter(company__state=state)
        if trek_name:
            treks = treks.filter(
                Q(name__icontains=trek_name)
                | Q(company__name__icontains=trek_name)
                | Q(description__icontains=trek_name)
            )
        if difficulty:
            treks = treks.filter(difficulty__iexact=difficulty)
        if max_price:
            treks = treks.filter(price__lte=max_price)

    if planner_form.is_valid():
        planner_profile = build_manual_profile(planner_form.cleaned_data)
        planner_active = has_profile_preferences(planner_profile)

    auto_profile = get_user_history_profile(request.user)
    recommendation_profile = merge_profiles(auto_profile, planner_profile)
    ai_mode_label = ""
    if planner_active and auto_profile:
        ai_mode_label = "Planner results tuned with your booking history"
    elif planner_active:
        ai_mode_label = "Planner results tuned to your stated preferences"
    elif auto_profile:
        ai_mode_label = "Auto-matched using your past bookings"

    trek_cards = build_trek_cards(treks.distinct())
    ai_recommendations = []
    if recommendation_profile:
        trek_cards = enhance_trek_cards(trek_cards, recommendation_profile)
        ai_recommendations = trek_cards[:3]
        if sort_option != "recommended":
            sort_trek_cards(trek_cards, sort_option)
    else:
        sort_trek_cards(trek_cards, sort_option)

    return render(
        request,
        "trek_list.html",
        {
            "filter_form": form,
            "planner_form": planner_form,
            "trek_cards": trek_cards,
            "selected_company": selected_company,
            "results_count": len(trek_cards),
            "ai_recommendations": ai_recommendations,
            "planner_active": planner_active,
            "ai_mode_label": ai_mode_label,
            "ai_profile_summary": describe_profile(recommendation_profile),
        },
    )


def trek_detail(request, trek_id):
    trek = get_object_or_404(Trek.objects.select_related("company__state"), id=trek_id)
    trek_card = build_trek_cards([trek])[0]
    departure_cards = get_departure_cards(trek)
    related_treks = enhance_trek_cards(
        build_trek_cards(
            Trek.objects.select_related("company__state")
            .exclude(id=trek.id)
        ),
        current_trek=trek,
    )[:3]

    return render(
        request,
        "trek_detail.html",
        {
            "trek": trek,
            "trek_card": trek_card,
            "trek_ai_insight": build_trek_insight(trek_card),
            "departure_cards": departure_cards,
            "related_treks": related_treks,
        },
    )


def trek_suggestions(request):
    query = (request.GET.get("q") or "").strip()
    if not query:
        return JsonResponse({"suggestions": []})

    q_lower = query.lower()
    candidates = Trek.objects.select_related("company__state").filter(
        Q(name__icontains=query)
        | Q(company__name__icontains=query)
        | Q(company__state__name__icontains=query)
        | Q(description__icontains=query)
    ).distinct()

    scored = []
    for trek in candidates:
        score = 0
        name = trek.name.lower()
        company = trek.company.name.lower()
        state = trek.company.state.name.lower()
        description = (trek.description or "").lower()

        if name.startswith(q_lower):
            score += 40
        elif q_lower in name:
            score += 20
        if company.startswith(q_lower):
            score += 18
        elif q_lower in company:
            score += 10
        if state.startswith(q_lower):
            score += 12
        elif q_lower in state:
            score += 6
        if q_lower in description:
            score += 4
        if trek.best_months and q_lower in trek.best_months.lower():
            score += 2

        scored.append((score, trek))

    scored.sort(key=lambda item: (-item[0], item[1].name))
    suggestions = [
        {
            "label": f"{trek.name} — {trek.company.name}, {trek.company.state.name}",
            "value": trek.name,
            "url": reverse("trek_detail", args=[trek.id]),
        }
        for score, trek in scored[:8]
    ]

    return JsonResponse({"suggestions": suggestions})


def ai_assistant(request):
    message = (request.GET.get("message") or "").strip()
    trek_id = request.GET.get("trek_id")
    current_trek = None

    if trek_id and str(trek_id).isdigit():
        current_trek = Trek.objects.select_related("company__state").filter(id=trek_id).first()

    if not message:
        suggestions = [
            "Find a beginner trek under Rs 8000",
            "Suggest a 4 day scenic trek",
            "How do bookings work here?",
        ]
        if current_trek:
            suggestions.insert(0, "Is this trek good for beginners?")
        return JsonResponse(
            {
                "reply": (
                    "Ask about budget, season, difficulty, or booking help and I will "
                    "suggest treks from the live listings on this site."
                ),
                "treks": [],
                "suggestions": suggestions[:3],
            }
        )

    all_trek_cards = build_trek_cards(Trek.objects.select_related("company__state").all())
    current_trek_card = build_trek_cards([current_trek])[0] if current_trek else None
    history_profile = get_user_history_profile(request.user)
    message_profile = parse_message_profile(message)
    effective_profile = merge_profiles(history_profile, message_profile)
    intent = detect_assistant_intent(message)
    lowered_message = message.lower()

    suggestions = [
        "Find a beginner trek under Rs 8000",
        "Suggest a short scenic trek",
        "What should I pack for this trek?",
    ]
    reply = ""
    trek_payload = []

    if intent == "booking":
        if current_trek:
            reply = (
                f"To book {current_trek.name}, open the booking form, choose a live departure, "
                "pick solo or group, and confirm the number of trekkers. The site checks seat "
                "availability before it confirms the booking."
            )
        else:
            reply = (
                "Open any trek detail page, review the upcoming departures, and use the booking "
                "form to select solo or group seats. The platform blocks overbooking automatically."
            )
    elif intent == "prepare":
        if current_trek_card:
            insight = build_trek_insight(current_trek_card)
            reply = f"{insight['headline']}. {insight['summary']} {' '.join(insight['tips'][:2])}"
            trek_payload = [serialize_assistant_trek(current_trek_card)]
        else:
            reply = (
                "Tell me the trek you are considering, and I can tailor the prep advice. In "
                "general, cardio, loaded walks, warm layers, and matching the season to your "
                "comfort level are the biggest wins."
            )
    elif intent == "weather":
        if current_trek:
            reply = f"For {current_trek.name}, the best months are {current_trek.best_months}. Check local weather forecasts closer to your dates for current conditions."
        else:
            reply = "Most Indian treks are best in pre-monsoon (March-May) or post-monsoon (September-November) seasons. Winter treks can be very cold at higher altitudes."
    elif intent == "cost":
        if current_trek:
            reply = f"{current_trek.name} costs Rs {current_trek.price:,} per person. This includes guide fees, permits, and basic accommodation."
        else:
            reply = "Trek prices typically range from Rs 3,000-15,000 depending on duration, difficulty, and inclusions. Check individual trek details for exact pricing."
    elif intent == "difficulty":
        if current_trek:
            reply = f"{current_trek.name} is rated as {current_trek.difficulty} difficulty. {current_trek.altitude}m altitude, {current_trek.distance}km distance over {current_trek.duration}."
        else:
            reply = "Difficulty levels: Easy (beginner-friendly), Moderate (some experience needed), Hard (challenging terrain and altitude)."
    elif intent == "duration":
        if current_trek:
            reply = f"{current_trek.name} is a {current_trek.duration} trek covering {current_trek.distance}km with {current_trek.altitude}m max altitude."
        else:
            reply = "Trek durations range from 1-2 day weekend trips to 8-10 day expeditions. Choose based on your fitness and available time."
    elif intent == "altitude":
        if current_trek:
            reply = f"{current_trek.name} reaches {current_trek.altitude}m altitude. Higher altitudes may require acclimatization and can be challenging."
        else:
            reply = "Indian treks range from low altitude valley walks (under 2000m) to high altitude passes (over 5000m). Higher altitudes need better fitness preparation."
    elif current_trek and (
        intent == "current_trek"
        or current_trek.name.lower() in lowered_message
        or "this trek" in lowered_message
        or "this one" in lowered_message
    ):
        scored_current = enhance_trek_cards(
            [current_trek_card],
            effective_profile or {"experience": "beginner"},
        )[0]
        similar_treks = enhance_trek_cards(
            [card for card in all_trek_cards if card["trek"].id != current_trek.id],
            effective_profile,
            current_trek=current_trek,
        )[:3]
        reply = (
            f"{current_trek.name} looks like a {scored_current['ai_score']} percent fit. "
            f"{scored_current['ai_primary_reason'].capitalize()}."
        )
        if len(scored_current["ai_reasons"]) > 1:
            reply += f" {scored_current['ai_reasons'][1].capitalize()}."
        trek_payload = [serialize_assistant_trek(card) for card in similar_treks]
    else:
        if effective_profile:
            ranked_treks = enhance_trek_cards(
                all_trek_cards,
                effective_profile,
                current_trek=current_trek if "similar" in lowered_message else None,
            )
            reply = describe_profile(effective_profile) or "These are the strongest matches right now."
            if has_profile_preferences(message_profile):
                reply += " Based on your message, these stand out most."
            else:
                reply += " Based on your activity on the site, these stand out most."
        elif current_trek:
            ranked_treks = enhance_trek_cards(
                [card for card in all_trek_cards if card["trek"].id != current_trek.id],
                current_trek=current_trek,
            )
            reply = f"If you like {current_trek.name}, these are the closest alternatives on the site right now."
        else:
            ranked_treks = build_trek_cards(Trek.objects.select_related("company__state").all())
            sort_trek_cards(ranked_treks, "soonest")
            reply = (
                "I can narrow the catalog by budget, month, duration, or difficulty. These are "
                "a few good live options to start with."
            )

        trek_payload = [
            serialize_assistant_trek(card)
            for card in ranked_treks[:3]
        ]

    return JsonResponse(
        {
            "reply": reply,
            "treks": trek_payload,
            "suggestions": suggestions,
        }
    )


def about(request):
    context = {
        "stats": {
            "states": State.objects.count(),
            "companies": Company.objects.count(),
            "treks": Trek.objects.count(),
            "departures": TrekDate.objects.filter(date__gte=timezone.localdate()).count(),
        }
    }
    return render(request, "about.html", context)
