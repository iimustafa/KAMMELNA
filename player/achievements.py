"""Achievements: rules over real records, stored once with the date of the event that unlocked them.

Adding an achievement means adding one Rule to RULES: a key, how it looks, and ``when(facts)`` returning the
moment it was earned (or None). Nothing else changes: sync() stores new ones, the passport lists them, and the
player is notified.

Facts come only from recorded data: games played (open matches attended, stadium bookings played, confirmed
tournament games), confirmed tournament events (goals), MVP results after voting closed, finished tournaments,
team memberships and ratings. Nothing is typed in by hand, so nothing can be claimed.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable

from django.conf import settings
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from matches.models import Match, Participant, PlayerRating
from teams.models import Membership, Team

from . import journey, stats
from .models import Achievement

log = logging.getLogger(__name__)


@dataclass
class Facts:
    played: list = field(default_factory=list)  # [(when, url)] oldest first
    wins: list = field(default_factory=list)
    goals: list = field(default_factory=list)  # one item per goal
    hat_tricks: list = field(default_factory=list)
    mvps: list = field(default_factory=list)
    titles: list = field(default_factory=list)
    runner_ups: list = field(default_factory=list)
    top_scorer: list = field(default_factory=list)
    captain: list = field(default_factory=list)
    teams: list = field(default_factory=list)
    organized: list = field(default_factory=list)
    numbers: dict = field(default_factory=dict)
    now: datetime | None = None


def facts(user, now=None):
    now = now or timezone.now()
    data = journey.overview(user, now)
    games = data["games"]
    f = Facts(numbers=data["numbers"], now=now)
    oldest = sorted(games, key=lambda g: g.when)
    played = [(g.when, g.url) for g in oldest if not g.absent]
    # A stadium booking counts as a game played, but its page is private: never link to it from an achievement.
    played += [(b.start, "") for b in stats._played_bookings(user, now).exclude(attendance=Booking.Attendance.NO_SHOW)]
    f.played = sorted(played, key=lambda row: row[0])
    for g in oldest:
        if g.kind == "tournament":
            if g.result == "win":
                f.wins.append((g.when, g.url))
            f.goals += [(g.when, g.url)] * g.goals
            if g.goals >= 3:
                f.hat_tricks.append((g.when, g.url))
        if g.mvp:
            f.mvps.append((g.when, g.url))
    for tournament, kind, final in reversed(journey.finishes(user)):
        row = (final.confirmed_at or journey._aware(tournament.ends_on), tournament.get_absolute_url())
        (f.titles if kind == "champion" else f.runner_ups).append(row)
    f.top_scorer = sorted((when, t.get_absolute_url() + "stats/") for t, _, when in journey.top_scorer_titles(user))
    for m in Membership.objects.filter(player=user).select_related("team").order_by("joined_at"):
        f.teams.append((m.joined_at, m.team.get_absolute_url()))
        if m.role == Membership.Role.CAPTAIN:
            f.captain.append((m.joined_at, m.team.get_absolute_url()))
    for team in Team.objects.filter(captain=user).exclude(pk__in=[m.team_id for m in Membership.objects.filter(player=user, role="captain")]):
        f.captain.append((team.created_at, team.get_absolute_url()))
    f.captain.sort(key=lambda row: row[0])
    f.organized = [(m.end, m.get_absolute_url()) for m in
                   Match.objects.filter(organizer=user, status=Match.Status.OPEN, end__lte=now).order_by("end")]
    return f


def nth(rows, n):
    return rows[n - 1] if len(rows) >= n else None


def _rated(f):
    n = f.numbers
    if n["rating"] is None or n["rating"] < 4.5 or n["ratings_count"] < 5:
        return None
    return (f.now, "")


def _reliable(f):
    n = f.numbers
    return (f.now, "") if n["attendance"] == 100 and n["played"] >= 5 else None


@dataclass(frozen=True)
class Rule:
    key: str
    icon: str
    name: str
    how: str
    when: Callable
    group: str = "play"  # play | cup | team
    notify: bool = True  # False when the event already sends its own notification (MVP, champion, runner-up)


RULES_LIST = [
    Rule("first_match", "⚽", "أول مباراة", "العب أول مباراة لك", lambda f: nth(f.played, 1)),
    Rule("matches_5", "5️⃣", "٥ مباريات", "العب ٥ مباريات", lambda f: nth(f.played, 5)),
    Rule("matches_10", "🔟", "١٠ مباريات", "العب ١٠ مباريات", lambda f: nth(f.played, 10)),
    Rule("matches_20", "🎖", "٢٠ مباراة", "العب ٢٠ مباراة", lambda f: nth(f.played, 20)),
    Rule("matches_50", "🏅", "نص المية", "العب ٥٠ مباراة", lambda f: nth(f.played, 50)),
    Rule("first_win", "🥇", "أول فوز", "افز بأول مباراة بطولة مع فريقك", lambda f: nth(f.wins, 1), "cup"),
    Rule("first_goal", "🎯", "أول هدف", "سجّل أول هدف لك في مباراة بطولة", lambda f: nth(f.goals, 1), "cup"),
    Rule("hat_trick", "🎩", "هاتريك", "سجّل ٣ أهداف في مباراة بطولة وحدة", lambda f: nth(f.hat_tricks, 1), "cup"),
    Rule("first_mvp", "♛", "أفضل لاعب", "افز بجائزة أفضل لاعب في مباراة", lambda f: nth(f.mvps, 1), notify=False),
    Rule("mvp_5", "👑", "نجم الملاعب", "افز بجائزة أفضل لاعب ٥ مرات", lambda f: nth(f.mvps, 5)),
    Rule("rated", "★", "مستوى عالي", "متوسط تقييمك ٤٫٥ أو أكثر من ٥ تقييمات", _rated),
    Rule("reliable", "✔", "ملتزم", "حضور ١٠٠٪ في ٥ مباريات أو أكثر", _reliable),
    Rule("champion", "🏆", "بطل بطولة", "افز ببطولة مع فريقك", lambda f: nth(f.titles, 1), "cup", notify=False),
    Rule("runner_up", "🥈", "وصيف بطولة", "وصّل فريقك لنهائي بطولة", lambda f: nth(f.runner_ups, 1), "cup", notify=False),
    Rule("top_scorer", "👟", "هدّاف بطولة", "كن الهدّاف (أو من الهدّافين) في بطولة انتهت", lambda f: nth(f.top_scorer, 1), "cup"),
    Rule("team_player", "◉", "لاعب فريق", "انضم لفريق", lambda f: nth(f.teams, 1), "team"),
    Rule("captain", "©", "قائد فريق", "صير قائد فريق", lambda f: nth(f.captain, 1), "team"),
    Rule("organizer", "📣", "منظم", "نظّم ٣ مباريات", lambda f: nth(f.organized, 3), "team"),
]
RULES = {rule.key: rule for rule in RULES_LIST}
TOURNAMENT_KEYS = {"champion", "runner_up", "top_scorer"}


def notify_window():
    return timedelta(days=getattr(settings, "ACHIEVEMENT_NOTIFY_DAYS", 14))


def _notify(user, rule, achievement):
    from notifications.models import Notification
    from notifications.services import notify

    url = reverse("passport", args=[user.username]) + "#achievements"
    if rule.key in TOURNAMENT_KEYS:
        title, body = "إنجاز جديد في سجلّك! 🏆", f"أضفت {rule.name} إلى إنجازاتك."
    else:
        title, body = "إنجاز جديد يا بطل! 🏆", f"فتحت إنجاز {rule.name}. كفو عليك!"
    notify(user, Notification.Kind.ACHIEVEMENT, title, body, url, key=f"achievement-{rule.key}", event="player.achievement")


def sync(user, now=None):
    """Store every achievement the player has earned and doesn't have yet. Returns the new ones.

    Only recent ones (earned within ACHIEVEMENT_NOTIFY_DAYS) are announced, so the first sync of an old account
    records its history quietly instead of sending a pile of notifications. Notifications go out after commit and a
    failure there never undoes the award.
    """
    if not user or not user.is_active or user.is_stadium_owner or user.is_scout or user.has_own_desk:
        return []
    now = now or timezone.now()
    have = set(Achievement.objects.filter(user=user).values_list("key", flat=True))
    if len(have) == len(RULES):
        return []
    f = facts(user, now)
    new = []
    for rule in RULES_LIST:
        if rule.key in have:
            continue
        hit = rule.when(f)
        if not hit:
            continue
        when, url = hit
        try:
            with transaction.atomic():
                achievement = Achievement.objects.create(user=user, key=rule.key, earned_at=when or now, url=url[:200])
        except IntegrityError:  # stored meanwhile by another request
            continue
        new.append(achievement)
        if rule.notify and achievement.earned_at >= now - notify_window():
            def send(rule=rule, achievement=achievement):
                try:
                    _notify(user, rule, achievement)
                except Exception:  # noqa: BLE001 - a notification must never undo the award
                    log.exception("achievement notification failed")
            transaction.on_commit(send)
    return new


def sync_safely(users):
    """For hooks after a platform action: award what's due, never raise into the action that triggered it."""
    for user in {u.pk: u for u in users if u}.values():
        try:
            sync(user)
        except Exception:  # noqa: BLE001
            log.exception("achievement sync failed for user %s", user.pk)


def sync_recent(now=None, hours=26):
    """For the scheduled command: players whose games ended or whose stats changed recently."""
    from accounts.models import User
    from tournaments.models import Appearance

    now = now or timezone.now()
    since = now - timedelta(hours=hours)
    ids = set(Participant.objects.filter(status=Participant.Status.JOINED, match__end__gt=since, match__end__lte=now)
              .values_list("player_id", flat=True))
    ids |= set(Appearance.objects.filter(fixture__confirmed_at__gt=since).values_list("player_id", flat=True))
    ids |= set(PlayerRating.objects.filter(created_at__gt=since).values_list("rated_id", flat=True))
    ids |= set(Membership.objects.filter(joined_at__gt=since).values_list("player_id", flat=True))
    ids |= set(Booking.objects.filter(end__gt=since, end__lte=now).values_list("player_id", flat=True))
    users = User.objects.filter(pk__in=ids, is_active=True)
    count = 0
    for user in users:
        try:
            count += len(sync(user, now))
        except Exception:  # noqa: BLE001
            log.exception("achievement sync failed for user %s", user.pk)
    return count


def listing(user, earned=None):
    """All rules with the player's progress: earned ones first (newest first), then the rest."""
    earned = {a.key: a for a in (earned if earned is not None else Achievement.objects.filter(user=user))}
    got = sorted((a for a in earned.values() if a.key in RULES), key=lambda a: a.earned_at, reverse=True)
    rows = [{"rule": a.rule, "earned": True, "at": a.earned_at, "url": a.url} for a in got]
    rows += [{"rule": r, "earned": False, "at": None, "url": ""} for r in RULES_LIST if r.key not in earned]
    return rows
