from django.contrib import admin

from .models import Entry, Fixture, Tournament


class EntryInline(admin.TabularInline):
    model = Entry
    extra = 0
    raw_id_fields = ("team", "registered_by")


@admin.register(Tournament)
class TournamentAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "starts_on", "status", "max_teams")
    list_filter = ("status", "city")
    raw_id_fields = ("organizer", "stadium", "champion")
    inlines = [EntryInline]


admin.site.register(Fixture)
