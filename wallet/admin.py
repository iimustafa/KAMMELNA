from django.contrib import admin

from .models import WalletPass


@admin.register(WalletPass)
class WalletPassAdmin(admin.ModelAdmin):
    list_display = ("serial", "user", "created_at")
    search_fields = ("serial", "user__username", "user__first_name")
    readonly_fields = ("serial", "created_at")
    exclude = ("card_key",)
