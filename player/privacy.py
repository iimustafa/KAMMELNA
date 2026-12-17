"""Who sees which parts of a player passport. Views and templates ask here; nothing decides on its own.

* The player and staff see everything.
* Others see what the player's passport settings allow (accounts.Profile: passport_visibility and the show_* flags).
* A minor's passport is never public: at most signed-in members see it, whatever is chosen.
* Scouts also need the player's scouting consent (scouting.PlayerPrivacy through scouting.policy): a scout who may
  not view the player, or whom the player hides the passport from, gets nothing; stats follow the scout setting too.
* Never shown to others: phone, email, date of birth, bookings, upcoming match places or the wallet card.
"""
from dataclasses import dataclass

from accounts.models import Profile


@dataclass
class Access:
    allowed: bool
    reason: str = ""  # login | private | scout
    stats: bool = False
    history: bool = False
    achievements: bool = False
    teams: bool = False
    is_me: bool = False


def is_minor(user):
    from scouting import policy

    age = policy.age(getattr(user.profile, "date_of_birth", None))
    return age is not None and age < policy.ADULT_AGE


def visibility(person):
    chosen = person.profile.passport_visibility
    if chosen == Profile.Visibility.PUBLIC and is_minor(person):
        return Profile.Visibility.MEMBERS
    return chosen


def access(person, viewer):
    p = person.profile
    if viewer.is_authenticated and (viewer.pk == person.pk or viewer.is_staff):
        return Access(True, stats=True, history=True, achievements=True, teams=True, is_me=viewer.pk == person.pk)
    level = visibility(person)
    if level == Profile.Visibility.PRIVATE:
        return Access(False, "private")
    if level == Profile.Visibility.MEMBERS and not viewer.is_authenticated:
        return Access(False, "login")
    stats_ok = p.show_stats
    if viewer.is_authenticated and viewer.is_scout:
        from scouting import policy

        if not policy.allowed(viewer, person, "passport"):
            return Access(False, "scout")
        stats_ok = stats_ok and policy.allowed(viewer, person, "stats")
    return Access(True, stats=stats_ok, history=p.show_history, achievements=p.show_achievements, teams=p.show_teams)
