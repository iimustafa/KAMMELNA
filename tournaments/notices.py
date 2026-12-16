"""Who hears about what in a tournament. Called by tournaments.services once the change has committed.

Recipients come from the real relationship to the event: the organizer for registrations, the players of the
teams involved for draws, games and results. ``notify`` then applies the category, each player's preferences
and the idempotency key, so nobody hears the same thing twice.
"""
from notifications import routing
from notifications.models import Notification
from notifications.services import notify, notify_many

K = Notification.Kind


def _players(*entries):
    seen = []
    for entry in entries:
        if entry is None:
            continue
        seen += [m.player for m in entry.team.memberships.select_related("player")]
    return seen


def _when(fixture, when=None):
    when = when or fixture.scheduled_at
    if not when:
        return "الموعد يتحدد"
    from django.utils import timezone

    local = timezone.localtime(when)
    return f"{local:%Y-%m-%d} الساعة {local:%H:%M}"


def _approved(tournament):
    return list(tournament.approved_entries().select_related("team"))


# ---- registration ----

def registered(entry, by):
    tournament, team = entry.tournament, entry.team
    if entry.status == entry.Status.APPROVED:
        notify_many(_players(entry), K.TOURNAMENT, "تم تسجيلكم! ورّنا الحماس 🔥",
                    f"{by} سجّل {team} في {tournament}. تبدأ {tournament.starts_on:%Y-%m-%d}.", tournament.get_absolute_url(),
                    key=f"entry-approved-{entry.pk}", event="tournament.registered")
        routing.tournament_registered(tournament, team)
        return
    notify(team.captain, K.TOURNAMENT, "وصل طلبكم، ننتظر موافقة المنظم ⏳", f"طلب تسجيل {team} في {tournament} عند المنظم.",
           tournament.get_absolute_url(), key=f"entry-submitted-{entry.pk}", event="tournament.submitted")
    notify(tournament.organizer, K.TOURNAMENT, f"طلب تسجيل جديد: {team}", f"{team} يبي يدخل {tournament}. اقبل أو ارفض من لوحة البطولة.",
           f"{tournament.get_absolute_url()}manage/", key=f"entry-request-{entry.pk}", event="tournament.request")


def decided(entry):
    tournament, team = entry.tournament, entry.team
    if entry.status == entry.Status.APPROVED:
        notify_many(_players(entry), K.TOURNAMENT, f"انقبلتوا في {tournament}! 🎉", f"المنظم وافق على تسجيل {team}.",
                    tournament.get_absolute_url(), key=f"entry-approved-{entry.pk}", event="tournament.approved")
        routing.tournament_registered(tournament, team)
    else:
        body = f"المنظم ما قبل تسجيل {team}." + (f" السبب: {entry.note}" if entry.note else "")
        notify(team.captain, K.TOURNAMENT, f"طلبكم في {tournament} ما انقبل", body, tournament.get_absolute_url(),
               key=f"entry-rejected-{entry.pk}", event="tournament.rejected")


def registration_closing(tournament):
    count = tournament.active_entries().count()
    return notify(tournament.organizer, K.TOURNAMENT, f"التسجيل في {tournament} يقفل بكرة ⏰",
                  f"عندك {count} من {tournament.max_teams} فريق. راجع الطلبات قبل القرعة.", f"{tournament.get_absolute_url()}manage/",
                  key=f"closing-{tournament.pk}-{tournament.registration_closes:%Y%m%d}", event="tournament.closing")


def registration_closed(tournament):
    count = tournament.approved_entries().count()
    notify(tournament.organizer, K.TOURNAMENT, f"قفل التسجيل في {tournament}",
           f"عندك {count} فريق مقبول. اسحب القرعة من لوحة البطولة لما تكون جاهز.", f"{tournament.get_absolute_url()}manage/",
           key=f"closed-{tournament.pk}", event="tournament.closed")


def tournament_cancelled(tournament):
    entries = list(tournament.active_entries().select_related("team"))
    notify_many(_players(*entries), K.TOURNAMENT, f"انلغت {tournament}", f"السبب: {tournament.cancel_reason}",
                tournament.get_absolute_url(), key=f"cancelled-{tournament.pk}", event="tournament.cancelled")


# ---- the draw ----

def bracket_published(tournament):
    notify_many(_players(*_approved(tournament)), K.TOURNAMENT, "المواجهات جاهزة، شوف مين خصمك 👀",
                f"نزلت قرعة {tournament} وجدول خروج المغلوب.", f"{tournament.get_absolute_url()}bracket/",
                key=f"tournament-start-{tournament.pk}-{tournament.bracket_published_at:%Y%m%d%H%M%S}", event="tournament.bracket")


def draw_reset(tournament):
    notify_many(_players(*_approved(tournament)), K.TOURNAMENT, f"المنظم أعاد قرعة {tournament}",
                "الجدول القديم انلغى، وبتوصلكم القرعة الجديدة أول ما تنزل.", tournament.get_absolute_url(), event="tournament.reset")


# ---- games ----

def fixture_scheduled(fixture, *, changed, when):
    if not fixture.home_id or not fixture.away_id:
        return
    title = "تغيّر موعد مباراتكم 📅" if changed else "تحدد موعد مباراتكم 📅"
    notify_many(_players(fixture.home, fixture.away), K.TOURNAMENT, title,
                f"{fixture.home.team} × {fixture.away.team} ({fixture.round_label}) — {_when(fixture, when)}.", fixture.get_absolute_url(),
                key=f"fixture-time-{fixture.pk}-{when:%Y%m%d%H%M}", event="tournament.schedule")


def fixture_status(fixture):
    text = {"postponed": "تأجلت", "abandoned": "توقفت", "cancelled": "انلغت"}.get(fixture.status)
    if not text:
        return
    body = f"{fixture.home.team} × {fixture.away.team} ({fixture.round_label})." + (f" {fixture.note}" if fixture.note else "")
    notify_many(_players(fixture.home, fixture.away), K.TOURNAMENT, f"مباراتكم {text}", body, fixture.get_absolute_url(),
                key=f"fixture-status-{fixture.pk}-{fixture.status}", event="tournament.fixture_status")


def fixture_reminder(fixture, player, now):
    from notifications.routing import _match_reminder

    return notify(player, K.REMINDER, _match_reminder(fixture.scheduled_at - now),
                  f"{fixture.home.team} × {fixture.away.team} في {fixture.tournament} ({fixture.round_label}) — {_when(fixture)}.",
                  fixture.get_absolute_url(), key=f"remind-fixture-{fixture.pk}-{int(fixture.scheduled_at.timestamp())}",
                  event="tournament.reminder")


def _score(fixture):
    if fixture.walkover:
        return "فوز إداري"
    text = f"{fixture.home_score}–{fixture.away_score}"
    if fixture.home_penalties is not None:
        text += f" (ترجيح {fixture.home_penalties}–{fixture.away_penalties})"
    return text


def result_confirmed(fixture):
    tournament = fixture.tournament
    winner, loser = fixture.winner, fixture.loser
    line = f"{fixture.home.team} {_score(fixture)} {fixture.away.team}"
    url = fixture.get_absolute_url()
    if fixture.round == tournament.rounds:
        notify_many(_players(winner), K.TOURNAMENT, "الكأس لكم! ألف مبروك يا أبطال 🏆",
                    f"{winner.team} بطل {tournament}، والكأس انضاف لجوازك. {line}", tournament.get_absolute_url(),
                    key=f"champion-{tournament.pk}-{winner.pk}", event="tournament.champion")
        notify_many(_players(loser), K.TOURNAMENT, f"وصيف {tournament} 🥈", f"نهائي قوي يا أبطال. {line}", url,
                    key=f"runner-up-{tournament.pk}-{loser.pk}", event="tournament.runner_up")
        others = [e for e in _approved(tournament) if e.pk not in (winner.pk, loser.pk)]
        notify_many(_players(*others) + [tournament.organizer], K.TOURNAMENT, f"انتهت {tournament} 🏁",
                    f"البطل {winner.team}. شوف الإحصائيات والهدافين.", f"{tournament.get_absolute_url()}stats/",
                    exclude=_players(winner, loser), key=f"finished-{tournament.pk}-{winner.pk}", event="tournament.finished")
        return
    next_round = tournament.round_name(fixture.round + 1)
    notify_many(_players(winner), K.TOURNAMENT, f"تأهلتوا لـ{next_round}! 🔥", f"{line}. جهّزوا للي بعدها.", url,
                key=f"qualified-{fixture.pk}-{winner.pk}", event="tournament.qualified")
    notify_many(_players(loser), K.TOURNAMENT, f"خرجتوا من {tournament}", f"{line}. ارفعوا راسكم، الجاية أحلى.", url,
                key=f"eliminated-{fixture.pk}-{loser.pk}", event="tournament.eliminated")
