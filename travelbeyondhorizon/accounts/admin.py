from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Booking, Company, CustomUser, Group, State, Trek, TrekDate


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "is_staff")
    list_filter = ("role", "is_staff", "is_superuser")
    fieldsets = UserAdmin.fieldsets + ((None, {"fields": ("role",)}),)
    add_fieldsets = UserAdmin.add_fieldsets + ((None, {"fields": ("role",)}),)


@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "state")
    list_filter = ("state",)
    search_fields = ("name", "state__name")


class TrekDateInline(admin.TabularInline):
    model = TrekDate
    extra = 1


@admin.register(Trek)
class TrekAdmin(admin.ModelAdmin):
    list_display = ("name", "company", "difficulty", "price", "altitude")
    list_filter = ("difficulty", "company__state", "company")
    search_fields = ("name", "company__name", "company__state__name")
    inlines = [TrekDateInline]


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("user", "trek", "booking_type", "num_people", "status")
    list_filter = ("booking_type", "status", "trek__company__state")
    search_fields = ("user__username", "trek__name")


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ("trek", "date", "max_size")
    list_filter = ("date", "trek")
    search_fields = ("trek__name",)


@admin.register(TrekDate)
class TrekDateAdmin(admin.ModelAdmin):
    list_display = ("trek", "date", "max_group_size")
    list_filter = ("trek",)
    search_fields = ("trek__name",)
