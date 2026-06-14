from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.db.models import Sum, Value
from django.db.models.functions import Coalesce

from .ai import MONTH_NUMBER_TO_NAME
from .models import Booking, CustomUser, State, Trek, TrekDate


class StyledFormMixin:
    def apply_widget_classes(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css_class = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css_class = "form-select"
            else:
                css_class = "form-control"

            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} {css_class}".strip()


class RegisterForm(StyledFormMixin, UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = CustomUser
        fields = ["username", "email", "role", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_widget_classes()
        self.fields["username"].widget.attrs["placeholder"] = "Choose a username"
        self.fields["email"].widget.attrs["placeholder"] = "name@example.com"
        self.fields["role"].widget.attrs["placeholder"] = "Select account type"
        self.fields["password1"].widget.attrs["placeholder"] = "Create a secure password"
        self.fields["password2"].widget.attrs["placeholder"] = "Repeat the password"
        self.fields["password1"].help_text = (
            "Use at least 8 characters and avoid common passwords."
        )
        self.fields["password2"].help_text = "Enter the same password again for verification."


class LoginForm(StyledFormMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_widget_classes()
        self.fields["username"].widget.attrs["placeholder"] = "Your username"
        self.fields["password"].widget.attrs["placeholder"] = "Your password"


class TrekFilterForm(StyledFormMixin, forms.Form):
    state = forms.ModelChoiceField(
        queryset=State.objects.none(),
        required=False,
        empty_label="All states",
    )
    trek = forms.CharField(required=False, max_length=120)
    difficulty = forms.ChoiceField(
        required=False,
        choices=(("", "All difficulties"), *Trek.DIFFICULTY_CHOICES),
    )
    max_price = forms.IntegerField(required=False, min_value=1)
    sort = forms.ChoiceField(
        required=False,
        choices=(
            ("recommended", "Recommended"),
            ("soonest", "Closest departure"),
            ("price_low", "Price: Low to high"),
            ("price_high", "Price: High to low"),
            ("altitude_high", "Altitude: High to low"),
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["state"].queryset = State.objects.order_by("name")
        self.apply_widget_classes()
        self.fields["trek"].widget.attrs["placeholder"] = "Search by trek or company"
        self.fields["trek"].widget.attrs["autocomplete"] = "off"
        self.fields["max_price"].widget.attrs["placeholder"] = "Budget in INR"


class AIPlannerForm(StyledFormMixin, forms.Form):
    EXPERIENCE_CHOICES = (
        ("", "Any experience level"),
        ("beginner", "Beginner friendly"),
        ("intermediate", "Intermediate"),
        ("advanced", "Advanced challenge"),
    )
    GOAL_CHOICES = (
        ("", "Balanced recommendation"),
        ("budget", "Best value"),
        ("weekend", "Short getaway"),
        ("summit", "High altitude"),
        ("scenic", "Scenic trail"),
        ("challenge", "Tougher route"),
    )

    experience = forms.ChoiceField(required=False, choices=EXPERIENCE_CHOICES)
    ai_budget = forms.IntegerField(required=False, min_value=1)
    ai_days = forms.IntegerField(required=False, min_value=1, label="Trip length")
    ai_month = forms.ChoiceField(
        required=False,
        choices=(("", "Any month"),)
        + tuple((str(number), name) for number, name in MONTH_NUMBER_TO_NAME.items()),
    )
    ai_goal = forms.ChoiceField(required=False, choices=GOAL_CHOICES)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_widget_classes()
        self.fields["ai_budget"].widget.attrs["placeholder"] = "Budget cap in INR"
        self.fields["ai_days"].widget.attrs["placeholder"] = "Maximum days"


class TrekDateChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.date:%d %b %Y} ({obj.seats_left} seats left)"


class BookingForm(StyledFormMixin, forms.Form):
    booking_type = forms.ChoiceField(
        choices=Booking.BOOKING_TYPES,
        initial="solo",
    )
    trek_date = TrekDateChoiceField(
        queryset=TrekDate.objects.none(),
        empty_label="Choose a departure",
    )
    num_people = forms.IntegerField(min_value=1, initial=1)

    def __init__(self, *args, trek, **kwargs):
        self.trek = trek
        super().__init__(*args, **kwargs)
        self.fields["trek_date"].queryset = trek.trekdate_set.order_by("date")
        self.apply_widget_classes()

        # Add participant fields dynamically based on num_people and booking_type
        booking_type = self.data.get('booking_type') if self.data else self.initial.get('booking_type', 'solo')
        num_people = int(self.data.get('num_people', 1)) if self.data else self.initial.get('num_people', 1)
        
        if booking_type == 'group' and num_people > 1:
            for i in range(num_people):
                self.fields[f'participant_name_{i}'] = forms.CharField(
                    max_length=100,
                    required=True,
                    label=f'Participant {i+1} Name',
                    widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Full name'})
                )
                self.fields[f'participant_email_{i}'] = forms.EmailField(
                    required=False,
                    label=f'Participant {i+1} Email',
                    widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'email@example.com'})
                )
                self.fields[f'participant_phone_{i}'] = forms.CharField(
                    max_length=15,
                    required=False,
                    label=f'Participant {i+1} Phone',
                    widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+91 XXXXX XXXXX'})
                )

    def clean(self):
        cleaned_data = super().clean()
        booking_type = cleaned_data.get("booking_type")
        trek_date = cleaned_data.get("trek_date")
        num_people = cleaned_data.get("num_people") or 1

        if booking_type == "solo":
            num_people = 1
        elif num_people < 2:
            self.add_error("num_people", "Group bookings must include at least 2 trekkers.")

        if trek_date:
            booked_seats = Booking.objects.filter(
                trek=self.trek,
                group__date=trek_date.date,
            ).aggregate(total=Coalesce(Sum("num_people"), Value(0)))["total"]
            seats_left = max(trek_date.max_group_size - booked_seats, 0)
            if num_people > seats_left:
                self.add_error(
                    "trek_date",
                    f"Only {seats_left} seat{'s' if seats_left != 1 else ''} left for this departure.",
                )

        # Validate participant fields for group bookings
        if booking_type == "group" and num_people > 1:
            for i in range(num_people):
                name_key = f'participant_name_{i}'
                if not cleaned_data.get(name_key):
                    self.add_error(name_key, f"Participant {i+1} name is required.")
                else:
                    cleaned_data[name_key] = cleaned_data[name_key].strip()

        cleaned_data["num_people"] = num_people
        return cleaned_data
