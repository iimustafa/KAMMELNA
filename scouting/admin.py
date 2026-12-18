from django.contrib import admin, messages

from . import services
from accounts.adminkit import ViewOnlyAdmin

from .models import ActivityAlert, PlayerPrivacy, ScoutAuditLog, ScoutBlock, ScoutProfile, ScoutRequest, WatchEntry, Watchlist


@admin.register(ScoutProfile)
class ScoutProfileAdmin(admin.ModelAdmin):
    list_display = ("display_name", "user", "organization", "city", "verification", "is_active", "created_at")
    list_filter = ("verification", "is_active", "city")
    search_fields = ("display_name", "organization", "user__username", "user__email")
    readonly_fields = ("verification", "verified_at", "verified_by", "created_at", "updated_at")
    raw_id_fields = ("user",)
    actions = ("approve", "reject")

    @admin.action(description="رجّع توثيق الكشافين المحددين")
    def approve(self, request, queryset):
        for profile in queryset:
            services.decide_verification(profile, by=request.user, approve=True)
        messages.success(request, "رجع التوثيق.")

    @admin.action(description="أوقف توثيق الكشافين المحددين (ما يقدرون يلقون اللاعبين)")
    def reject(self, request, queryset):
        for profile in queryset:
            services.decide_verification(profile, by=request.user, approve=False)
        messages.success(request, "انوقف التوثيق.")


@admin.register(ScoutRequest)
class ScoutRequestAdmin(admin.ModelAdmin):
    list_display = ("kind", "scout", "player", "status", "reported", "created_at")
    list_filter = ("kind", "status", "reported")
    search_fields = ("scout__username", "scout__first_name", "player__username", "player__first_name")
    date_hierarchy = "created_at"
    list_select_related = ("scout", "player")
    raw_id_fields = ("scout", "player")


@admin.register(ScoutAuditLog)
class ScoutAuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "target", "detail")
    list_filter = ("action",)
    search_fields = ("actor__username", "detail")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False  # the audit trail is append-only


@admin.register(PlayerPrivacy)
class PlayerPrivacyAdmin(ViewOnlyAdmin):
    """The player's own consent to scouts. Only the player changes it, from their privacy page."""
    list_display = ("user", "discoverable", "show_passport", "show_stats", "share_matches", "accept_contact", "accept_trials", "updated_at")
    list_filter = ("discoverable", "show_passport", "show_stats", "accept_contact", "accept_trials")
    search_fields = ("user__username", "user__first_name", "user__last_name")
    list_select_related = ("user",)


@admin.register(ScoutBlock)
class ScoutBlockAdmin(ViewOnlyAdmin):
    list_display = ("player", "scout", "created_at")
    search_fields = ("player__username", "scout__username")
    list_select_related = ("player", "scout")


class WatchEntryInline(admin.TabularInline):
    model = WatchEntry
    extra = 0
    fields = ("player", "priority", "notify", "added_at")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Watchlist)
class WatchlistAdmin(admin.ModelAdmin):
    list_display = ("name", "scout", "created_at", "updated_at")
    search_fields = ("name", "scout__username")
    list_select_related = ("scout",)
    raw_id_fields = ("scout",)
    inlines = [WatchEntryInline]


@admin.register(ActivityAlert)
class ActivityAlertAdmin(ViewOnlyAdmin):
    list_display = ("scout", "player", "kind", "event", "hours_before", "starts_at", "created_at")
    list_filter = ("kind", "hours_before")
    search_fields = ("scout__username", "player__username")
    list_select_related = ("scout", "player")
    can_delete = True


# Scouting notes stay out of the admin on purpose: they are a scout's private working notes about a player.
