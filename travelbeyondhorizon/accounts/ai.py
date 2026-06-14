import re
from collections import Counter
from datetime import timedelta
from statistics import mean

from django.utils import timezone


MONTH_NAME_TO_NUMBER = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

MONTH_NUMBER_TO_NAME = {
    1: "January",
    2: "February",
    3: "March",
    4: "April",
    5: "May",
    6: "June",
    7: "July",
    8: "August",
    9: "September",
    10: "October",
    11: "November",
    12: "December",
}

MONTH_PATTERN = re.compile(
    r"\b("
    r"january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|"
    r"august|aug|september|sep|october|oct|november|nov|december|dec"
    r")\b"
)


def parse_duration_days(duration_text):
    if not duration_text:
        return 0

    day_match = re.search(r"(\d+)\s*day", duration_text, re.IGNORECASE)
    if day_match:
        return int(day_match.group(1))

    number_match = re.search(r"(\d+)", duration_text)
    if number_match:
        return int(number_match.group(1))

    return 0


def expand_month_window(best_months):
    if not best_months:
        return set()

    lowered = best_months.lower()
    month_matches = [
        MONTH_NAME_TO_NUMBER[token]
        for token in MONTH_PATTERN.findall(lowered)
    ]
    if not month_matches:
        return set()

    unique_months = list(dict.fromkeys(month_matches))
    if len(unique_months) >= 2 and any(
        connector in lowered for connector in (" to ", "-", " through ", " till ", " until ")
    ):
        start, end = unique_months[0], unique_months[1]
        expanded = {start}
        current = start
        while current != end:
            current = (current % 12) + 1
            expanded.add(current)
        return expanded

    return set(unique_months)


def difficulty_rank(difficulty):
    difficulty_map = {
        "easy": 1,
        "moderate": 2,
        "hard": 3,
    }
    return difficulty_map.get((difficulty or "").strip().lower(), 2)


def build_history_profile(bookings):
    bookings = list(bookings)
    if not bookings:
        return {}

    trek_difficulties = [booking.trek.difficulty for booking in bookings if booking.trek_id]
    common_difficulty = Counter(trek_difficulties).most_common(1)[0][0]
    duration_values = [
        parse_duration_days(booking.trek.duration)
        for booking in bookings
        if booking.trek_id
    ]
    duration_values = [value for value in duration_values if value]
    month_values = Counter(
        month
        for booking in bookings
        for month in expand_month_window(booking.trek.best_months)
    )

    profile = {
        "experience": "beginner",
        "budget": round(mean(booking.trek.price for booking in bookings if booking.trek_id)),
        "max_days": round(mean(duration_values)) if duration_values else None,
        "preferred_month": month_values.most_common(1)[0][0] if month_values else None,
        "goal": "balanced",
        "difficulty_anchor": common_difficulty,
        "price_anchor": round(mean(booking.trek.price for booking in bookings if booking.trek_id)),
        "duration_anchor": round(mean(duration_values)) if duration_values else None,
        "state_history": {
            booking.trek.company.state.name.lower()
            for booking in bookings
            if booking.trek_id
        },
        "source": "history",
    }

    common_rank = difficulty_rank(common_difficulty)
    if common_rank == 1:
        profile["experience"] = "beginner"
    elif common_rank == 2:
        profile["experience"] = "intermediate"
    else:
        profile["experience"] = "advanced"

    if profile["max_days"] and profile["max_days"] <= 4:
        profile["goal"] = "weekend"
    elif common_rank == 3:
        profile["goal"] = "challenge"
    elif profile["budget"] and profile["budget"] <= 7000:
        profile["goal"] = "budget"

    return profile


def build_manual_profile(cleaned_data):
    if not cleaned_data:
        return {}

    preferred_month = cleaned_data.get("ai_month")
    profile = {
        "experience": cleaned_data.get("experience") or None,
        "budget": cleaned_data.get("ai_budget"),
        "max_days": cleaned_data.get("ai_days"),
        "preferred_month": int(preferred_month) if preferred_month else None,
        "goal": cleaned_data.get("ai_goal") or None,
        "source": "planner",
    }

    return {
        key: value
        for key, value in profile.items()
        if value not in (None, "", set(), [])
    }


def merge_profiles(base_profile, override_profile):
    merged = dict(base_profile or {})
    for key, value in (override_profile or {}).items():
        if value not in (None, "", set(), []):
            merged[key] = value
    return merged


def has_profile_preferences(profile):
    return any(
        profile.get(key)
        for key in ("experience", "budget", "max_days", "preferred_month", "goal")
    )


def describe_profile(profile):
    if not profile:
        return ""

    parts = []
    experience = profile.get("experience")
    if experience == "beginner":
        parts.append("beginner-friendly treks")
    elif experience == "intermediate":
        parts.append("balanced moderate routes")
    elif experience == "advanced":
        parts.append("challenge-ready trails")

    if profile.get("budget"):
        parts.append(f"budget around Rs {profile['budget']:,}")
    if profile.get("max_days"):
        parts.append(f"roughly {profile['max_days']}-day trips")
    if profile.get("preferred_month"):
        month_name = MONTH_NUMBER_TO_NAME.get(profile["preferred_month"])
        if month_name:
            parts.append(f"best enjoyed around {month_name}")

    if not parts:
        return ""

    return "AI is optimizing for " + ", ".join(parts) + "."


def parse_message_profile(message):
    lowered = (message or "").lower()
    if not lowered:
        return {}

    profile = {}

    if any(term in lowered for term in ("beginner", "easy", "first trek", "first time")):
        profile["experience"] = "beginner"
    elif any(term in lowered for term in ("intermediate", "moderate")):
        profile["experience"] = "intermediate"
    elif any(term in lowered for term in ("advanced", "hard", "challenging", "difficult")):
        profile["experience"] = "advanced"

    budget_match = re.search(
        r"(?:under|below|within|budget(?:\s+of)?)\s*(?:rs\.?|inr)?\s*([\d,]+)",
        lowered,
    )
    if budget_match:
        profile["budget"] = int(budget_match.group(1).replace(",", ""))

    day_match = re.search(r"(\d+)\s*(?:day|days|night|nights)", lowered)
    if day_match:
        profile["max_days"] = int(day_match.group(1))

    month_match = MONTH_PATTERN.search(lowered)
    if month_match:
        profile["preferred_month"] = MONTH_NAME_TO_NUMBER[month_match.group(1)]

    if any(term in lowered for term in ("cheap", "affordable", "budget")):
        profile["goal"] = "budget"
    elif any(term in lowered for term in ("weekend", "quick getaway", "short trip")):
        profile["goal"] = "weekend"
    elif any(term in lowered for term in ("summit", "peak", "altitude")):
        profile["goal"] = "summit"
    elif any(term in lowered for term in ("scenic", "views", "beautiful")):
        profile["goal"] = "scenic"
    elif any(term in lowered for term in ("challenge", "push myself", "tough")):
        profile["goal"] = "challenge"

    return profile


def detect_assistant_intent(message):
    lowered = (message or "").lower()

    if any(term in lowered for term in ("book", "booking", "reserve", "payment", "checkout")):
        return "booking"
    if any(term in lowered for term in ("pack", "prepare", "fitness", "training", "acclimat", "what to bring", "equipment")):
        return "prepare"
    if any(term in lowered for term in ("recommend", "suggest", "find", "best", "good trek", "which trek", "looking for")):
        return "recommend"
    if any(term in lowered for term in ("this trek", "this one", "similar to this", "like this")):
        return "current_trek"
    if any(term in lowered for term in ("weather", "climate", "rain", "snow", "temperature")):
        return "weather"
    if any(term in lowered for term in ("cost", "price", "expensive", "cheap", "budget", "money")):
        return "cost"
    if any(term in lowered for term in ("difficulty", "hard", "easy", "challenging", "level")):
        return "difficulty"
    if any(term in lowered for term in ("duration", "days", "long", "short", "time")):
        return "duration"
    if any(term in lowered for term in ("altitude", "height", "summit", "peak")):
        return "altitude"

    return "general"


def _add_reason(reasons, reason_text):
    if reason_text and reason_text not in reasons:
        reasons.append(reason_text)


def enhance_trek_cards(trek_cards, profile=None, current_trek=None):
    today = timezone.localdate()
    far_future = today + timedelta(days=3650)
    enhanced_cards = []

    for original_card in trek_cards:
        card = dict(original_card)
        trek = card["trek"]
        reasons = []
        score = 42

        days = parse_duration_days(trek.duration)
        difficulty = difficulty_rank(trek.difficulty)
        months = expand_month_window(trek.best_months)

        experience = (profile or {}).get("experience")
        if experience == "beginner":
            if difficulty == 1:
                score += 24
                _add_reason(reasons, "easy difficulty makes it friendlier for a first mountain trip")
            elif difficulty == 2:
                score += 10
                _add_reason(reasons, "moderate profile works if you want a measured step up")
            else:
                score -= 18
        elif experience == "intermediate":
            if difficulty == 2:
                score += 22
                _add_reason(reasons, "difficulty sits in the sweet spot for an intermediate trekker")
            elif difficulty == 1:
                score += 12
                _add_reason(reasons, "lighter effort can work well as a relaxed trip")
            else:
                score += 12
                _add_reason(reasons, "harder route gives you a stronger progression option")
        elif experience == "advanced":
            if difficulty == 3:
                score += 22
                _add_reason(reasons, "hard trail profile suits a challenge-focused plan")
            elif difficulty == 2:
                score += 14
                _add_reason(reasons, "moderate effort still keeps the trail engaging")
            else:
                score += 6

        budget = (profile or {}).get("budget")
        if budget:
            if trek.price <= budget:
                score += 18
                _add_reason(reasons, f"price stays inside your Rs {budget:,} budget")
            elif trek.price <= round(budget * 1.15):
                score += 6
                _add_reason(reasons, "price is slightly above budget but still close")
            else:
                score -= 12

        max_days = (profile or {}).get("max_days")
        if max_days and days:
            if days <= max_days:
                score += 14
                _add_reason(reasons, f"{days}-day format fits your schedule well")
            elif days <= max_days + 1:
                score += 4
                _add_reason(reasons, "trip length is only a little above your target")
            else:
                score -= 10

        preferred_month = (profile or {}).get("preferred_month")
        if preferred_month:
            if preferred_month in months:
                score += 18
                _add_reason(
                    reasons,
                    f"best season includes {MONTH_NUMBER_TO_NAME.get(preferred_month, 'your preferred month')}",
                )
            else:
                score -= 8

        goal = (profile or {}).get("goal")
        if goal == "weekend":
            if days and days <= 4:
                score += 18
                _add_reason(reasons, "short itinerary makes it a stronger weekend option")
            else:
                score -= 8
        elif goal == "budget":
            if trek.price <= ((profile or {}).get("budget") or 7000):
                score += 12
                _add_reason(reasons, "it stands out as one of the better value picks")
        elif goal == "summit":
            if trek.altitude >= 12000:
                score += 18
                _add_reason(reasons, "higher altitude gives you a stronger summit-style payoff")
        elif goal == "scenic":
            if 10 <= trek.distance <= 30:
                score += 12
                _add_reason(reasons, "distance and pace lean toward a scenic trail experience")
        elif goal == "challenge":
            if difficulty == 3 or trek.altitude >= 13000:
                score += 18
                _add_reason(reasons, "altitude and effort make it a more demanding trail")

        difficulty_anchor = (profile or {}).get("difficulty_anchor")
        if difficulty_anchor and trek.difficulty == difficulty_anchor:
            score += 10
            _add_reason(reasons, "difficulty is close to the kind of trek you have booked before")

        price_anchor = (profile or {}).get("price_anchor")
        if price_anchor and abs(trek.price - price_anchor) <= max(round(price_anchor * 0.2), 1000):
            score += 8
            _add_reason(reasons, "price is close to your recent booking pattern")

        duration_anchor = (profile or {}).get("duration_anchor")
        if duration_anchor and days and abs(days - duration_anchor) <= 1:
            score += 8
            _add_reason(reasons, "duration matches the pace you usually book")

        state_history = (profile or {}).get("state_history") or set()
        state_name = trek.company.state.name.lower()
        if state_history:
            if state_name in state_history:
                score += 6
                _add_reason(reasons, "it keeps you in a state you already seem to enjoy")
            else:
                score += 4
                _add_reason(reasons, "it adds a fresh state without straying too far from your pattern")

        if current_trek and trek.id != current_trek.id:
            if trek.company.state_id == current_trek.company.state_id:
                score += 14
                _add_reason(reasons, f"same state gives it a similar vibe to {current_trek.name}")
            if difficulty_rank(trek.difficulty) == difficulty_rank(current_trek.difficulty):
                score += 10
                _add_reason(reasons, "difficulty profile feels similar to the trek you are viewing")

            current_days = parse_duration_days(current_trek.duration)
            if current_days and days and abs(days - current_days) <= 1:
                score += 8
                _add_reason(reasons, "trip length is close to the current trek")
            if abs(trek.price - current_trek.price) <= 2000:
                score += 8
                _add_reason(reasons, "price sits in a similar range to the current trek")
            if abs(trek.altitude - current_trek.altitude) <= 2500:
                score += 8
                _add_reason(reasons, "altitude profile is close to the current trek")

        next_departure = card.get("next_departure")
        if next_departure:
            days_until_departure = (next_departure - today).days
            if days_until_departure <= 30:
                score += 8
                _add_reason(reasons, "a live departure is coming up soon")
            elif days_until_departure <= 60:
                score += 4

        if card.get("seats_left", 0) <= 3 and card.get("seats_left", 0) > 0:
            score += 4
            _add_reason(reasons, "limited seats can make this a timely booking")

        if not reasons:
            _add_reason(reasons, "it is a balanced pick across price, difficulty, and departures")

        card["ai_score"] = max(18, min(score, 99))
        card["ai_reasons"] = reasons[:3]
        card["ai_primary_reason"] = reasons[0]
        enhanced_cards.append(card)

    enhanced_cards.sort(
        key=lambda item: (
            -item["ai_score"],
            item["next_departure"] is None,
            item["next_departure"] or far_future,
            item["trek"].price,
        )
    )
    return enhanced_cards


def build_trek_insight(trek_card):
    trek = trek_card["trek"]
    days = parse_duration_days(trek.duration)

    if trek.difficulty == "Easy":
        headline = "Good first Himalayan pick"
        summary = (
            f"{trek.name} stays on the friendlier side of the scale, so it works well for "
            "newer trekkers who still want a proper mountain experience."
        )
    elif trek.difficulty == "Moderate":
        headline = "Balanced step-up trail"
        summary = (
            f"{trek.name} is a strong middle-ground option if you want altitude and effort "
            "without jumping straight into the hardest category."
        )
    else:
        headline = "Built for a challenge-driven plan"
        summary = (
            f"{trek.name} leans into altitude and effort, so it is a better fit for trekkers "
            "who already know they want a tougher route."
        )

    tips = [
        f"Best season currently listed is {trek.best_months}.",
        f"Plan for about {days or 'a multi-day'} days on trail and transfers.",
    ]

    if trek.altitude >= 12000:
        tips.append("Prioritize layering and a steady pace because the altitude is high enough to feel serious.")
    if trek.difficulty in ("Moderate", "Hard"):
        tips.append("A few weeks of stairs, cardio, and loaded walks will make the trip feel much smoother.")
    if trek_card.get("seats_left", 0) <= 3 and trek_card.get("seats_left", 0) > 0:
        tips.append(f"Only {trek_card['seats_left']} seats are left across listed departures, so booking early matters.")
    elif trek_card.get("next_departure"):
        tips.append(
            f"The next live departure is on {trek_card['next_departure']:%d %b %Y}, which makes it a practical near-term option."
        )

    return {
        "headline": headline,
        "summary": summary,
        "tips": tips[:3],
    }
