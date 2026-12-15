from django.contrib import admin

from .models import AppleDevice, AppleRegistration, WalletPass


@admin.register(WalletPass)
class WalletPassAdmin(admin.ModelAdmin):
    list_display = ("serial", "user", "apple_downloaded_at", "google_link_issued_at", "last_synced_at", "last_sync_error")
    search_fields = ("serial", "user__username", "user__first_name")
    readonly_fields = ("serial", "fingerprint", "content_updated_at", "apple_downloaded_at", "google_link_issued_at",
                       "google_fingerprint", "last_sync_error", "last_synced_at", "created_at")
    exclude = ("auth_token",)


@admin.register(AppleDevice)
class AppleDeviceAdmin(admin.ModelAdmin):
    list_display = ("__str__", "created_at")
    exclude = ("push_token",)


admin.site.register(AppleRegistration)
