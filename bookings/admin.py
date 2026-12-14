from django.contrib import admin

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("reference", "stadium", "player", "start", "end", "total_price", "status")
    list_filter = ("status", "stadium__city", "stadium")
    search_fields = ("reference", "player__phone", "player__email", "player__first_name", "stadium__name")
    date_hierarchy = "start"
    list_select_related = ("stadium", "player")
    readonly_fields = ("reference", "created_at", "cancelled_at", "cancelled_by")
    autocomplete_fields = ("stadium", "player")
