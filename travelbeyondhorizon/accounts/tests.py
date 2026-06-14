from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Booking, Company, CustomUser, Group, State, Trek, TrekDate


class TrekMarketplaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = CustomUser.objects.create_user(
            username="explorer",
            password="StrongPass123",
            role="trekker",
        )
        cls.state = State.objects.create(name="Uttarakhand")
        cls.other_state = State.objects.create(name="Himachal Pradesh")
        cls.company = Company.objects.create(name="Peak Trails", state=cls.state)
        cls.other_company = Company.objects.create(
            name="Snowline Adventures",
            state=cls.other_state,
        )
        cls.trek = Trek.objects.create(
            name="Kedarkantha Trek",
            company=cls.company,
            description="A winter summit trail.",
            difficulty="Moderate",
            price=6500,
            duration="5 Days / 4 Nights",
            altitude=12500,
            distance=20,
            best_months="December to April",
            itinerary="Day 1 arrival\nDay 5 summit",
        )
        cls.other_trek = Trek.objects.create(
            name="Hampta Pass Trek",
            company=cls.other_company,
            description="A crossover alpine adventure.",
            difficulty="Hard",
            price=9500,
            duration="6 Days / 5 Nights",
            altitude=14100,
            distance=28,
            best_months="June to September",
            itinerary="Day 1 camp\nDay 6 finish",
        )
        cls.departure = TrekDate.objects.create(
            trek=cls.trek,
            date=timezone.localdate() + timedelta(days=15),
            max_group_size=5,
        )
        cls.other_departure = TrekDate.objects.create(
            trek=cls.other_trek,
            date=timezone.localdate() + timedelta(days=22),
            max_group_size=10,
        )

    def test_trek_list_filters_by_state_and_difficulty(self):
        response = self.client.get(
            reverse("trek_list"),
            {
                "state": self.state.id,
                "difficulty": "Moderate",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["trek_cards"]), 1)
        self.assertEqual(response.context["trek_cards"][0]["trek"], self.trek)

    def test_booking_blocks_when_requested_people_exceed_seats_left(self):
        group = Group.objects.create(
            trek=self.trek,
            date=self.departure.date,
            max_size=self.departure.max_group_size,
        )
        Booking.objects.create(
            user=self.user,
            trek=self.trek,
            group=group,
            num_people=4,
            booking_type="group",
            status="confirmed",
        )

        self.client.force_login(self.user)
        response = self.client.post(
            reverse("book_trek", args=[self.trek.id]),
            {
                "booking_type": "group",
                "trek_date": self.departure.id,
                "num_people": 2,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Only 1 seat left for this departure.")
        self.assertEqual(Booking.objects.filter(trek=self.trek).count(), 1)

    def test_solo_booking_is_saved_with_single_person_and_confirmed_status(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("book_trek", args=[self.trek.id]),
            {
                "booking_type": "solo",
                "trek_date": self.departure.id,
                "num_people": 4,
            },
            follow=True,
        )

        self.assertRedirects(response, reverse("my_bookings"))
        booking = Booking.objects.get(trek=self.trek, user=self.user)
        self.assertEqual(booking.num_people, 1)
        self.assertEqual(booking.status, "confirmed")

    def test_trek_list_ai_planner_surfaces_best_match(self):
        response = self.client.get(
            reverse("trek_list"),
            {
                "experience": "beginner",
                "ai_budget": 7000,
                "ai_days": 5,
                "ai_goal": "budget",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["planner_active"])
        self.assertEqual(response.context["ai_recommendations"][0]["trek"], self.trek)

    def test_ai_assistant_returns_matching_trek_recommendation(self):
        response = self.client.get(
            reverse("ai_assistant"),
            {"message": "Recommend a beginner trek under Rs 7000"},
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["treks"][0]["name"], self.trek.name)
        self.assertTrue(data["reply"])

    def test_trek_detail_includes_ai_insight_and_scored_related_treks(self):
        response = self.client.get(reverse("trek_detail", args=[self.trek.id]))

        self.assertEqual(response.status_code, 200)
        self.assertIn("trek_ai_insight", response.context)
        self.assertTrue(response.context["trek_ai_insight"]["headline"])
        self.assertEqual(response.context["related_treks"][0]["trek"], self.other_trek)
        self.assertIn("ai_score", response.context["related_treks"][0])
