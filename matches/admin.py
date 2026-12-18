from django.contrib import admin

from accounts.adminkit import ViewOnlyAdmin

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
    search_fields = ("stadium__name", "organizer__username", "organizer__first_name", "organizer__last_name")
    date_hierarchy = "start"
    list_select_related = ("stadium",)
    raw_id_fields = ("booking", "organizer", "team", "stadium")
    inlines = [ParticipantInline]


@admin.register(PlayerRating)
class PlayerRatingAdmin(ViewOnlyAdmin):
    """Ratings follow the match rules (participants only, once, within the voting window). Staff can remove abuse."""
    list_display = ("match", "rater", "rated", "score", "comment", "created_at")
    list_filter = ("score",)
    search_fields = ("rater__username", "rated__username", "comment")
    date_hierarchy = "created_at"
    list_select_related = ("match", "rater", "rated")
    can_delete = True


@admin.register(MvpVote)
class MvpVoteAdmin(ViewOnlyAdmin):
    list_display = ("match", "voter", "nominee", "created_at")
    search_fields = ("voter__username", "nominee__username")
    date_hierarchy = "created_at"
    list_select_related = ("match", "voter", "nominee")
    can_delete = True
