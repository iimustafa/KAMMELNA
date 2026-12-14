from django.contrib import admin

from .models import Booking, Review


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("reference", "stadium", "player", "start", "end", "total_price", "status", "attendance")
    list_filter = ("status", "attendance", "stadium__city", "stadium")
    search_fields = ("reference", "player__phone", "player__email", "player__first_name", "stadium__name")
    date_hierarchy = "start"
    list_select_related = ("stadium", "player")
    readonly_fields = ("reference", "created_at", "cancelled_at", "cancelled_by")
    autocomplete_fields = ("stadium", "player")


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("stadium", "player", "overall", "cleanliness", "pitch", "facilities", "created_at")
    list_filter = ("overall", "stadium")
    search_fields = ("stadium__name", "player__first_name", "comment")
    list_select_related = ("stadium", "player")
    readonly_fields = ("booking", "stadium", "player", "created_at")
