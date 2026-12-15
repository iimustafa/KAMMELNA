from django.contrib import admin

from .models import Match, MvpVote, Participant, PlayerRating


class ParticipantInline(admin.TabularInline):
    model = Participant
    extra = 0
    raw_id_fields = ("player",)
    readonly_fields = ("checkin_code",)


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = ("display_title", "stadium", "start", "capacity", "fee", "status")
    list_filter = ("status", "level")
    raw_id_fields = ("booking", "organizer", "team", "stadium")
    inlines = [ParticipantInline]


admin.site.register(PlayerRating)
admin.site.register(MvpVote)
