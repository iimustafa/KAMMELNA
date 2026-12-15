"""Who may see what. Every scout page and alert goes through here; templates never decide access on their own.

Rules:
- A scout is a scout account (User.Role.SCOUT) with an active ScoutProfile. Scouts and stadium owners are never
  shown as players.
- A player is visible to scouts only if they turned on "discoverable", are 18 or older by the date of birth in their
  profile (minors, and players with no date of birth, are never shown: guardian consent isn't built), haven't
  blocked the scout, and the scout's verification hasn't been withdrawn by staff (scouts are verified on signup).
- Each detail (stats, passport, upcoming matches, sessions, venue, contact, trials) is its own switch on top.
"""
from datetime import date

from django.db.models import Q
from django.utils import timezone

from accounts.models import User

from .models import PlayerPrivacy, ScoutBlock, ScoutProfile

ADULT_AGE = 18


def scout_profile(user):
    if not user.is_authenticated or not user.is_scout:
        return None
    return ScoutProfile.objects.filter(user=user, is_active=True).first()


def is_scout(user):
    return scout_profile(user) is not None


def can_become_scout(user):
    """Only scout accounts have a scout profile: the role is chosen at signup, like a stadium owner's."""
    return user.is_authenticated and user.is_scout


def adult_cutoff(today=None):
    """Latest date of birth that makes someone an adult today."""
    today = today or timezone.localdate()
    try:
        return today.replace(year=today.year - ADULT_AGE)
    except ValueError:  # 29 February
        return today.replace(year=today.year - ADULT_AGE, day=28)


def age(dob, today=None):
    if not dob:
        return None
    today = today or timezone.localdate()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def is_adult(user):
    dob = getattr(getattr(user, "profile", None), "date_of_birth", None)
    return dob is not None and dob <= adult_cutoff()


def privacy(user):
    """The player's settings, or unsaved defaults (all sharing off) if they never opened the page."""
    return PlayerPrivacy.objects.filter(user=user).first() or PlayerPrivacy(user=user)


def visible_players(scout):
    """Players this scout may find. A queryset, so search and pagination stay in the database."""
    profile = scout_profile(scout)
    if profile is None or not profile.is_verified:  # staff withdrew this scout's verification
        return User.objects.none()
    qs = (
        User.objects.filter(is_active=True, scout_privacy__discoverable=True,
                            profile__date_of_birth__lte=adult_cutoff())
        .exclude(role__in=[User.Role.STADIUM_OWNER, User.Role.SCOUT])
        .exclude(pk=scout.pk)
        .exclude(pk__in=ScoutBlock.objects.filter(scout=scout).values("player_id"))
    )
    return qs


def can_view(scout, player):
    return visible_players(scout).filter(pk=player.pk).exists()


def allowed(scout, player, what):
    """``what``: stats, passport, matches, sessions, venue, contact, trial."""
    if not can_view(scout, player):
        return False
    p = privacy(player)
    return {
        "stats": p.show_stats, "passport": p.show_passport, "matches": p.share_matches,
        "sessions": p.share_sessions, "venue": p.share_venue and (p.share_matches or p.share_sessions),
        "contact": p.accept_contact, "trial": p.accept_trials,
    }[what]


def sharing(player):
    """(matches, sessions, venue) the player shares, or all False if they aren't visible to scouts at all."""
    p = privacy(player)
    if not p.discoverable or not is_adult(player):
        return False, False, False
    return p.share_matches, p.share_sessions, p.share_venue


def scout_may_hear(scout, player):
    """Alerts reach a scout only while they could still view the player."""
    return can_view(scout, player)


def age_range_filter(group, today=None):
    """Q on profile__date_of_birth for an age group like "22-25" or "31+"."""
    today = today or timezone.localdate()

    def born_before(years):  # at least ``years`` old
        try:
            return today.replace(year=today.year - years)
        except ValueError:
            return date(today.year - years, today.month, 28)

    if group.endswith("+"):
        return Q(profile__date_of_birth__lte=born_before(int(group[:-1])))
    low, high = (int(x) for x in group.split("-"))
    after = born_before(high + 1)
    return Q(profile__date_of_birth__lte=born_before(low), profile__date_of_birth__gt=after)
