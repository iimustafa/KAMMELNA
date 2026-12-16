from django.contrib import admin

from .models import Appearance, Entry, Fixture, FixtureEvent, Tournament, TournamentLog


class EntryInline(admin.TabularInline):
    model = Entry
    extra = 0
    fields = ("team", "status", "seed", "registered_by", "note", "created_at")
    readonly_fields = ("created_at",)
    raw_id_fields = ("team", "registered_by")


@admin.register(Tournament)
class TournamentAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "starts_on", "status", "max_teams", "requires_approval")
    list_filter = ("status", "city", "sport", "requires_approval")
    search_fields = ("name",)
    raw_id_fields = ("organizer", "stadium", "champion")
    inlines = [EntryInline]


class EventInline(admin.TabularInline):
    model = FixtureEvent
    extra = 0
    raw_id_fields = ("player", "assist")


@admin.register(Fixture)
class FixtureAdmin(admin.ModelAdmin):
    list_display = ("__str__", "tournament", "round", "slot", "status", "home_score", "away_score", "winner")
    list_filter = ("status",)
    raw_id_fields = ("tournament", "home", "away", "winner", "match", "mvp", "stadium", "confirmed_by")
    inlines = [EventInline]


@admin.register(TournamentLog)
class TournamentLogAdmin(admin.ModelAdmin):
    list_display = ("tournament", "action", "by", "created_at")
    list_filter = ("action",)
    raw_id_fields = ("tournament", "by")

    def has_change_permission(self, request, obj=None):
        return False  # history stays as recorded


admin.site.register(Appearance)
