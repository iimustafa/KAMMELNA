import random

from django.db import IntegrityError, transaction

from notifications.models import Notification
from notifications import routing
from notifications.services import notify

from .models import Entry, Fixture, FixtureEvent, Tournament


class TournamentError(Exception):
    pass


def can_organize(user):
    return user.is_authenticated and (user.is_organizer or user.is_staff or user.is_superuser)


def _team_members(team):
    return [m.player for m in team.memberships.select_related("player")]


def open_registration(tournament, *, by):
    if by.pk != tournament.organizer_id and not by.is_staff:
        raise TournamentError("فتح التسجيل للمنظم بس.")
    if tournament.status != Tournament.Status.DRAFT:
        raise TournamentError("التسجيل مفتوح أو البطولة بدأت.")
    tournament.status = Tournament.Status.OPEN
    tournament.save(update_fields=["status"])


def register(tournament, team, *, by, today=None):
    if not team.is_captain(by):
        raise TournamentError("تسجيل الفريق يكون من القائد.")
    if not tournament.registration_open(today):
        raise TournamentError("التسجيل مقفل لهالبطولة.")
    members = team.memberships.count()
    if members < tournament.min_players:
        raise TournamentError(f"لازم يكون في فريقك {tournament.min_players} لاعبين على الأقل. عندك {members}.")
    with transaction.atomic():
        locked = Tournament.objects.select_for_update().get(pk=tournament.pk)
        if locked.entries.count() >= locked.max_teams:
            raise TournamentError("البطولة اكتملت.")
        try:
            entry = Entry.objects.create(tournament=locked, team=team, registered_by=by)
        except IntegrityError:
            raise TournamentError("فريقك مسجّل في البطولة من قبل.")
    for player in _team_members(team):
        notify(player, Notification.Kind.TOURNAMENT, "تم تسجيلك! ورّنا الحماس 🔥",
               f"{by} سجّل {team} في {tournament}. تبدأ {tournament.starts_on:%Y-%m-%d}.", tournament.get_absolute_url())
    routing.tournament_registered(tournament, team)
    return entry


def withdraw(tournament, team, *, by):
    if not team.is_captain(by):
        raise TournamentError("سحب الفريق يكون من القائد.")
    if tournament.status != Tournament.Status.OPEN:
        raise TournamentError("ما تقدر تنسحب بعد بداية البطولة.")
    if Entry.objects.filter(tournament=tournament, team=team).delete()[0]:
        routing.tournament_withdrawn(tournament, team)


def _advance(fixture):
    """Put the fixture's winner into the next round, or crown the champion after the final."""
    tournament = fixture.tournament
    if fixture.round == tournament.rounds:
        tournament.champion = fixture.winner
        tournament.status = Tournament.Status.FINISHED
        tournament.save(update_fields=["champion", "status"])
        for player in _team_members(fixture.winner.team):
            notify(player, Notification.Kind.TOURNAMENT, "الكأس لكم! ألف مبروك يا أبطال 🏆", f"{fixture.winner.team} بطل {tournament}، والكأس انضاف لجوازك.",
                   tournament.get_absolute_url(), key=f"champion-{tournament.pk}")
        return
    nxt = Fixture.objects.get(tournament=tournament, round=fixture.round + 1, slot=fixture.slot // 2)
    if fixture.slot % 2 == 0:
        nxt.home = fixture.winner
    else:
        nxt.away = fixture.winner
    nxt.save(update_fields=["home", "away"])


def start(tournament, *, by, seed=None):
    """Close registration and draw the knockout bracket.

    The bracket is the smallest power of two that fits the teams, so every first-round game has at least one
    team; the teams left without an opponent (byes) go straight to the second round.
    """
    if by.pk != tournament.organizer_id and not by.is_staff:
        raise TournamentError("بدء البطولة للمنظم بس.")
    if tournament.status != Tournament.Status.OPEN:
        raise TournamentError("البطولة لازم يكون تسجيلها مفتوح عشان تبدأ.")
    entries = list(tournament.entries.select_related("team"))
    if len(entries) < 2:
        raise TournamentError("تحتاج فريقين على الأقل عشان تبدأ.")
    random.Random(seed).shuffle(entries)
    size = 2
    while size < len(entries):
        size *= 2
    pair_count = size // 2
    byes = size - len(entries)
    # Byes go to every other slot first, so they're spread over both halves of the bracket.
    bye_slots = set((list(range(0, pair_count, 2)) + list(range(1, pair_count, 2)))[:byes])
    pool = entries[:]
    with transaction.atomic():
        tournament.fixtures.all().delete()
        tournament.bracket_size = size
        tournament.status = Tournament.Status.ONGOING
        tournament.save(update_fields=["bracket_size", "status"])
        for rnd in range(1, tournament.rounds + 1):
            for slot in range(size // 2 ** rnd):
                Fixture.objects.create(tournament=tournament, round=rnd, slot=slot)
        for slot in range(pair_count):
            fixture = Fixture.objects.get(tournament=tournament, round=1, slot=slot)
            fixture.home = pool.pop(0)
            if slot in bye_slots:
                fixture.winner, fixture.is_bye = fixture.home, True
            else:
                fixture.away = pool.pop(0)
            fixture.save()
            if fixture.is_bye:
                _advance(fixture)
    for entry in entries:
        for player in _team_members(entry.team):
            notify(player, Notification.Kind.TOURNAMENT, "المواجهات جاهزة، شوف مين خصمك 👀", f"{tournament} انطلقت وجدول المباريات نزل.",
                   tournament.get_absolute_url(), key=f"tournament-start-{tournament.pk}")
    return tournament


def record_result(fixture, *, by, home_score, away_score, penalties_winner=None):
    tournament = fixture.tournament
    if by.pk != tournament.organizer_id and not by.is_staff:
        raise TournamentError("تسجيل النتائج للمنظم بس.")
    if tournament.status != Tournament.Status.ONGOING:
        raise TournamentError("البطولة مو جارية.")
    if not fixture.ready:
        raise TournamentError("المباراة ما اكتمل طرفيها أو نتيجتها مسجلة.")
    if home_score < 0 or away_score < 0:
        raise TournamentError("النتيجة لازم تكون أرقام موجبة.")
    if home_score == away_score:
        if penalties_winner not in ("home", "away"):
            raise TournamentError("النتيجة تعادل: اختر مين فاز بالترجيح.")
        winner = fixture.home if penalties_winner == "home" else fixture.away
    else:
        winner = fixture.home if home_score > away_score else fixture.away
    with transaction.atomic():
        fixture.home_score, fixture.away_score, fixture.winner = home_score, away_score, winner
        fixture.save(update_fields=["home_score", "away_score", "winner"])
        _advance(fixture)
    return fixture


def schedule(fixture, *, by, when):
    if by.pk != fixture.tournament.organizer_id and not by.is_staff:
        raise TournamentError("جدولة المباريات للمنظم بس.")
    fixture.scheduled_at = when
    fixture.save(update_fields=["scheduled_at"])


def bracket(tournament):
    rounds = []
    fixtures = list(tournament.fixtures.select_related("home__team", "away__team", "winner"))
    for number in range(1, tournament.rounds + 1):
        rounds.append({"number": number, "name": tournament.round_name(number), "fixtures": [f for f in fixtures if f.round == number]})
    return rounds


def team_history(team):
    from django.db.models import Q

    return (
        Fixture.objects.filter(winner__isnull=False, is_bye=False)
        .filter(Q(home__team=team) | Q(away__team=team))
        .select_related("tournament", "home__team", "away__team", "winner")
        .order_by("-tournament__starts_on", "-round")
    )


def _is_member(entry, user):
    return entry.team.memberships.filter(player=user).exists()


def add_event(fixture, *, by, entry, kind, player, assist=None, minute=None):
    tournament = fixture.tournament
    if by.pk != tournament.organizer_id and not by.is_staff:
        raise TournamentError("تسجيل أحداث المباراة للمنظم بس.")
    if not fixture.is_played:
        raise TournamentError("سجّل نتيجة المباراة أول.")
    if entry.pk not in (fixture.home_id, fixture.away_id):
        raise TournamentError("الفريق مو من طرفي المباراة.")
    other = fixture.away if entry.pk == fixture.home_id else fixture.home
    Kind = FixtureEvent.Kind
    if kind == Kind.OWN_GOAL:
        if not _is_member(other, player):
            raise TournamentError(f"الهدف العكسي يكون من لاعب في {other.team}.")
        assist = None
    elif not _is_member(entry, player):
        raise TournamentError(f"{player} مو من لاعبي {entry.team}.")
    if kind not in (Kind.GOAL,):
        assist = None
    if assist is not None:
        if assist.pk == player.pk:
            raise TournamentError("ما يصير اللاعب يصنع لنفسه.")
        if not _is_member(entry, assist):
            raise TournamentError(f"صانع الهدف لازم يكون من {entry.team}.")
    if kind in (Kind.GOAL, Kind.OWN_GOAL):
        score = fixture.home_score if entry.pk == fixture.home_id else fixture.away_score
        logged = fixture.events.filter(entry=entry, kind__in=(Kind.GOAL, Kind.OWN_GOAL)).count()
        if logged >= score:
            raise TournamentError(f"{entry.team} سجّل {score} أهداف بس، وكلها مسجّلة.")
    if kind == Kind.RED and fixture.events.filter(player=player, kind=Kind.RED).exists():
        raise TournamentError(f"{player} أخذ حمراء في هالمباراة من قبل.")
    return FixtureEvent.objects.create(fixture=fixture, entry=entry, kind=kind, player=player, assist=assist, minute=minute)


def remove_event(event, *, by):
    if by.pk != event.fixture.tournament.organizer_id and not by.is_staff:
        raise TournamentError("حذف الأحداث للمنظم بس.")
    event.delete()
