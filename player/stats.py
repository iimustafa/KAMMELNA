"""A player's numbers, from real records only: matches they joined, bookings they played, ratings and votes."""
from collections import Counter, defaultdict

from django.db.models import Avg, Count, Q
from django.utils import timezone

from bookings.models import Booking
from matches.models import Match, MvpVote, Participant, PlayerRating
from teams.models import Membership
from tournaments.models import Tournament


def _ended_entries(user, now):
    return Participant.objects.filter(
        player=user, status=Participant.Status.JOINED, match__status=Match.Status.OPEN, match__end__lte=now,
    )


def _played_bookings(user, now):
    # A booking that is also an open match is counted once, as the match.
    return Booking.objects.confirmed().filter(player=user, end__lte=now).filter(Q(match__isnull=True) | Q(match__status=Match.Status.CANCELLED))


def mvp_awards(user, now=None):
    """Matches where this player got the most MVP votes (ties count), once voting has closed.

    Inside ``player.journey.cached()`` (a page being drawn) the answer is worked out once per minute."""
    now = now or timezone.now()
    from player.journey import memo_for

    memo = memo_for(user)
    if memo is None:
        return _mvp_awards(user, now)
    key = ("mvp", int(now.timestamp() // 60))
    if key not in memo:
        memo[key] = _mvp_awards(user, now)
    return list(memo[key])


def _mvp_awards(user, now):
    match_ids = set(MvpVote.objects.filter(nominee=user).values_list("match_id", flat=True))
    matches = [m for m in Match.objects.filter(pk__in=match_ids).select_related("stadium") if m.voting_closed(now)]
    if not matches:
        return []
    # All the votes of those matches in one query, instead of one query per match.
    counts = defaultdict(Counter)
    for match_id, nominee_id in MvpVote.objects.filter(match__in=matches).values_list("match_id", "nominee_id"):
        counts[match_id][nominee_id] += 1
    return [m for m in matches if counts[m.pk] and counts[m.pk].get(user.pk) == max(counts[m.pk].values())]


def summary(user, now=None):
    now = now or timezone.now()
    entries = _ended_entries(user, now)
    bookings = _played_bookings(user, now)
    match_total = entries.count()
    match_absent = entries.filter(no_show=True).count()
    booking_total = bookings.exclude(attendance="").count()  # only bookings the stadium recorded count for attendance
    booking_absent = bookings.filter(attendance=Booking.Attendance.NO_SHOW).count()
    played = (match_total - match_absent) + bookings.exclude(attendance=Booking.Attendance.NO_SHOW).count()
    rating = PlayerRating.objects.filter(rated=user).aggregate(avg=Avg("score"), n=Count("pk"))
    recorded = match_total + booking_total
    absent = match_absent + booking_absent
    return {
        "played": played,
        "rating": round(rating["avg"], 1) if rating["avg"] is not None else None,
        "ratings_count": rating["n"],
        "mvp": len(mvp_awards(user, now)),
        "teams": Membership.objects.filter(player=user).count(),
        "attendance": round(100 * (recorded - absent) / recorded) if recorded else None,
        "titles": Tournament.objects.filter(champion__team__memberships__player=user).distinct().count(),
        "organized": Match.objects.filter(organizer=user, status=Match.Status.OPEN, end__lte=now).count(),
    }


def history(user, now=None, limit=12):
    """Recent games, newest first: matches joined and stadium bookings played."""
    now = now or timezone.now()
    rows = []
    for entry in _ended_entries(user, now).select_related("match", "match__stadium").order_by("-match__start")[:limit]:
        rows.append({
            "start": entry.match.start, "title": entry.match.display_title, "place": entry.match.stadium,
            "url": entry.match.get_absolute_url(), "kind": "مباراة", "absent": entry.no_show,
        })
    for booking in _played_bookings(user, now).select_related("stadium").order_by("-start")[:limit]:
        rows.append({
            "start": booking.start, "title": f"حجز {booking.stadium.get_size_display()}", "place": booking.stadium,
            "url": booking.get_absolute_url(), "kind": "حجز", "absent": booking.attendance == Booking.Attendance.NO_SHOW,
        })
    rows.sort(key=lambda r: r["start"], reverse=True)
    return rows[:limit]


BADGES = [
    # key, icon, name, how to earn, test
    ("first", "⚽", "أول مباراة", "العب أول مباراة لك", lambda s: s["played"] >= 1),
    ("ten", "🔟", "١٠ مباريات", "العب ١٠ مباريات", lambda s: s["played"] >= 10),
    ("fifty", "🏅", "نص المية", "العب ٥٠ مباراة", lambda s: s["played"] >= 50),
    ("mvp", "♛", "أفضل لاعب", "افز بجائزة MVP مرة", lambda s: s["mvp"] >= 1),
    ("mvp5", "👑", "نجم الملاعب", "افز بجائزة MVP خمس مرات", lambda s: s["mvp"] >= 5),
    ("rated", "★", "مستوى عالي", "متوسط تقييمك ٤٫٥ أو أكثر من ٥ تقييمات", lambda s: (s["rating"] or 0) >= 4.5 and s["ratings_count"] >= 5),
    ("reliable", "✔", "ملتزم", "حضور ١٠٠٪ في ٥ مباريات أو أكثر", lambda s: s["attendance"] == 100 and s["played"] >= 5),
    ("team", "◉", "لاعب فريق", "انضم لفريق", lambda s: s["teams"] >= 1),
    ("organizer", "📣", "منظم", "نظّم ٣ مباريات", lambda s: s["organized"] >= 3),
    ("champion", "🏆", "بطل", "افز ببطولة مع فريقك", lambda s: s["titles"] >= 1),
]


def badges(stats):
    return [{"key": k, "icon": i, "name": n, "how": h, "earned": test(stats)} for k, i, n, h, test in BADGES]


def upcoming(user, now=None, limit=6):
    """What's next for the player: matches they joined or wait for, and their own stadium bookings."""
    now = now or timezone.now()
    rows = []
    for entry in (
        Participant.objects.filter(player=user, status__in=[Participant.Status.JOINED, Participant.Status.WAITING],
                                   match__status=Match.Status.OPEN, match__end__gt=now)
        .select_related("match", "match__stadium").order_by("match__start")[:limit]
    ):
        rows.append({"start": entry.match.start, "end": entry.match.end, "title": entry.match.display_title,
                     "place": entry.match.stadium, "url": entry.match.get_absolute_url(), "kind": "match", "entry": entry})
    for booking in (
        Booking.objects.active().filter(player=user, end__gt=now)
        .filter(Q(match__isnull=True) | Q(match__status=Match.Status.CANCELLED))
        .select_related("stadium").order_by("start")[:limit]
    ):
        rows.append({"start": booking.start, "end": booking.end, "title": f"حجز {booking.stadium.get_size_display()}",
                     "place": booking.stadium, "url": booking.get_absolute_url(), "kind": "booking", "booking": booking})
    rows.sort(key=lambda r: r["start"])
    return rows[:limit]


def suggested_matches(user, now=None, limit=4):
    from matches.models import level_for_skill

    now = now or timezone.now()
    profile = getattr(user, "profile", None)
    mine = Participant.objects.filter(player=user).exclude(status__in=(Participant.Status.LEFT, Participant.Status.REMOVED)).values("match_id")
    qs = Match.objects.upcoming(now).exclude(pk__in=mine).with_counts().select_related("stadium")
    if profile and profile.skill_level:
        qs = qs.filter(level__in=["any", level_for_skill(profile.skill_level)])
    near = list(qs.filter(stadium__city=profile.city)[:limit]) if profile and profile.city else []
    if len(near) < limit:
        near += list(qs.exclude(pk__in=[m.pk for m in near])[: limit - len(near)])
    return [m for m in near if m.spots_left > 0] or near
