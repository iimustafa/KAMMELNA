from django.contrib import admin

from .models import Notification, NotificationPreference, PushSubscription


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "kind", "event", "created_at", "read_at")
    list_filter = ("kind",)
    search_fields = ("title", "user__phone", "user__email")
    raw_id_fields = ("user",)


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "remind_hours", "quiet_start", "quiet_end", "updated_at")
    raw_id_fields = ("user",)


@admin.register(PushSubscription)
class PushSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("user", "label", "created_at", "last_success_at", "failures")
    raw_id_fields = ("user",)
    exclude = ("p256dh", "auth")  # the device's keys stay out of view
    readonly_fields = ("endpoint",)
