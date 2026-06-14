from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone


class CustomUser(AbstractUser):
    ROLE_CHOICES = (
        ("trekker", "Trekker"),
        ("company", "Company"),
    )

    role = models.CharField(max_length=10, choices=ROLE_CHOICES)

    class Meta:
        ordering = ("username",)


class State(models.Model):
    name = models.CharField(max_length=100)
    image = models.ImageField(upload_to="states/", null=True, blank=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Company(models.Model):
    name = models.CharField(max_length=100)
    state = models.ForeignKey(State, on_delete=models.CASCADE)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Trek(models.Model):
    DIFFICULTY_CHOICES = (
        ("Easy", "Easy"),
        ("Moderate", "Moderate"),
        ("Hard", "Hard"),
    )

    name = models.CharField(max_length=100)
    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    description = models.TextField()
    difficulty = models.CharField(max_length=50)
    price = models.IntegerField()
    duration = models.CharField(max_length=50)
    altitude = models.IntegerField()
    distance = models.IntegerField()
    best_months = models.CharField(max_length=100)
    itinerary = models.TextField()
    image = models.ImageField(upload_to="treks/", null=True, blank=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name

    @property
    def next_departure(self):
        return (
            self.trekdate_set.filter(date__gte=timezone.localdate())
            .order_by("date")
            .first()
        )

    @property
    def total_capacity(self):
        return self.trekdate_set.aggregate(
            total=Coalesce(Sum("max_group_size"), Value(0))
        )["total"]

    @property
    def total_booked(self):
        return self.booking_set.aggregate(
            total=Coalesce(Sum("num_people"), Value(0))
        )["total"]


class Group(models.Model):
    trek = models.ForeignKey(Trek, on_delete=models.CASCADE)
    date = models.DateField()
    max_size = models.IntegerField(default=5)

    class Meta:
        ordering = ("date", "trek__name")

    def __str__(self):
        return f"{self.trek.name} - {self.date}"


class Booking(models.Model):
    BOOKING_TYPES = (
        ("solo", "Solo"),
        ("group", "Group"),
    )
    STATUS_CHOICES = (
        ("pending", "Pending"),
        ("confirmed", "Confirmed"),
        ("cancelled", "Cancelled"),
    )

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    trek = models.ForeignKey(Trek, on_delete=models.CASCADE)
    group = models.ForeignKey(Group, on_delete=models.SET_NULL, null=True, blank=True)
    num_people = models.IntegerField()
    booking_type = models.CharField(max_length=20)
    status = models.CharField(max_length=20, default="pending")

    class Meta:
        ordering = ("-id",)

    def __str__(self):
        return f"{self.user} - {self.trek}"

    @property
    def departure_date(self):
        return self.group.date if self.group else None

    @property
    def total_price(self):
        return self.num_people * self.trek.price


class Participant(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=15, blank=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} - {self.booking}"


class TrekDate(models.Model):
    trek = models.ForeignKey(Trek, on_delete=models.CASCADE)
    date = models.DateField()
    max_group_size = models.IntegerField(default=5)

    class Meta:
        ordering = ("date", "trek__name")

    def __str__(self):
        return f"{self.trek.name} - {self.date}"

    @property
    def booked_seats(self):
        return Booking.objects.filter(
            trek=self.trek,
            group__date=self.date,
        ).aggregate(total=Coalesce(Sum("num_people"), Value(0)))["total"]

    @property
    def seats_left(self):
        return max(self.max_group_size - self.booked_seats, 0)
