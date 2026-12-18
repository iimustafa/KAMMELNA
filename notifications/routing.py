"""Who hears about an event.

Recipients come from the user's real relationship to the event (they organize the match, own the stadium,
run the tournament, captain the team, are staff), never from the dashboard they happen to be using. Each
function here is called by the app where the event happens, after its data is saved. ``notify`` then applies
category relevance, preferences and idempotency, so nobody gets a notification twice or out of their role.
"""
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .models import Notification, NotificationPreference
from .services import notify, notify_many

K = Notification.Kind


def admins():
    from accounts.models import User

    return User.objects.filter(is_active=True, is_staff=True)


# ---- match organizers ----

def match_joined(match, entry):
    """The organizer hears who joined their match or its waiting list, and when it fills up."""
    from matches.services import when

    organizer = match.organizer
    if entry.player_id == organizer.pk:
        return
    player = entry.player
    profile = getattr(player, "profile", None)
    about = [("اللاعب", player),
             ("المركز", profile.get_position_display() if profile and profile.position else ""),
             ("المدينة", getattr(profile, "city", ""))]
    if entry.is_joined:
        from matches.services import match_facts

        notify(organizer, K.MATCH, "لاعب جديد دخل معكم، العدد يزيد ⚽",
               f"{player} دخل {match.display_title} يوم {when(match)}.", match.get_absolute_url(), event="match.player_joined",
               details=about + match_facts(match)[:5])
        joined = match.participants.filter(status="joined").count()
        if joined >= match.capacity:
            notify(organizer, K.MATCH, "كمّلنا! مباراتك اكتملت ✅", f"{match.display_title}: {joined} من {match.capacity} لاعب.",
                   match.get_absolute_url(), key=f"match-full-{match.pk}-{match.capacity}", event="match.full")
    else:
        notify(organizer, K.WAITLIST, "فيه لاعب مدفّي الدكة ينتظر يدخل ⏳",
               f"{entry.player} على الدكة في {match.display_title}، لأنها مكتملة.", match.get_absolute_url(), event="match.player_waiting")


def match_left(match, player, promoted=None):
    if player.pk == match.organizer_id:
        return
    body = f"{player} انسحب من {match.display_title}." + (f" {promoted.player} أخذ مكانه من الدكة." if promoted else "")
    notify(match.organizer, K.MATCH, "لاعب انسحب من المباراة", body, match.get_absolute_url(), event="match.player_left")


def match_updated(match, changed):
    """Joined and waiting players hear that the organizer changed the match details."""
    if not changed:
        return
    players = [p.player for p in match.participants.filter(status__in=("joined", "waiting")).select_related("player")]
    notify_many(players, K.MATCH, "المنظم غيّر في المباراة، شيّك قبل تجي 📝", f"تعدّل {'، '.join(changed)} في {match.display_title}.",
                match.get_absolute_url(), exclude=[match.organizer], event="match.updated")


# ---- stadium owners and admins ----

def stadium_submitted(stadium, again=False):
    title = "فيه ملعب ينتظر مراجعتك 🏟️"
    if again:
        title += " (بعد التعديل)"
    notify_many(admins(), K.ADMIN, title, f"{stadium} — {stadium.city}، من {stadium.owner}.",
                f"/admin/stadiums/stadium/{stadium.pk}/change/", event="stadium.submitted")


def stadium_decided(stadium):
    if stadium.status == stadium.Status.APPROVED:
        title, body = "مبروك! اعتمدنا ملعبك، يلا نبدأ 🏟️", f"{stadium} صار يطلع للاعبين ويستقبل الحجوزات."
    else:
        title = "باقي خطوة على اعتماد ملعبك، راجع الملاحظات"
        body = stadium.review_note or f"ما قدرنا نعتمد {stadium} للحين. عدّل بياناته وبنراجعه من جديد."
    notify(stadium.owner, K.STADIUM, title, body, "/stadiums/mine/", event=f"stadium.{stadium.status}")


def stadium_reviewed(review):
    stadium = review.stadium
    notify(stadium.owner, K.STADIUM, "كفو! ملعبك أخذ تقييم حلو 🔥" if review.overall >= 4 else "أحد قيّم ملعبك، شف رأيه ⭐",
           f"{stadium}: {review.overall} من ٥.", "/owner/reviews/",
           key=f"review-{review.pk}", event="stadium.reviewed")


def scout_reported(request):
    notify_many(admins(), K.ADMIN, "عندك بلاغ جديد يحتاج مراجعة", f"لاعب بلّغ على طلب من {request.scout}: {request.report_reason}",
                f"/admin/scouting/scoutrequest/{request.pk}/change/", key=f"scout-report-{request.pk}", event="scout.reported")


# ---- tournament organizers and teams ----

def tournament_registered(tournament, team):
    count = tournament.approved_entries().count()
    notify(tournament.organizer, K.TOURNAMENT, "فريق جديد دخل البطولة 🔥",
           f"{team} دخل {tournament}، وصار عندك {count} من {tournament.max_teams} فريق.", tournament.get_absolute_url(), event="tournament.registered")
    if count >= tournament.max_teams:
        notify(tournament.organizer, K.TOURNAMENT, "كفو! اكتمل عدد الفرق 🏆", f"{tournament} وصلت {tournament.max_teams} فرق. يمديك تبدأ البطولة.",
               tournament.get_absolute_url(), key=f"tournament-full-{tournament.pk}", event="tournament.full")


def tournament_withdrawn(tournament, team):
    notify(tournament.organizer, K.TOURNAMENT, f"{team} انسحب من {tournament}", "انفتح مكان لفريق ثاني.",
           tournament.get_absolute_url(), event="tournament.withdrawn")


def team_member_left(team, player):
    notify(team.captain, K.TEAM, f"{player} طلع من {team}", "ما عاد عضو في الفريق.", team.get_absolute_url(), event="team.left")


def team_member_removed(team, player, by):
    notify(player, K.TEAM, f"القائد شالك من {team}", "ما عاد اسمك في الفريق.", "/teams/", event="team.removed")


# ---- account safety ----

def password_changed(user):
    notify(user, K.SECURITY, "تغيّرت كلمة السر", "إذا ما غيّرتها أنت، غيّرها الحين وتواصل مع تقسيمة.", "/me/settings/",
           event="security.password_changed")


# ---- scheduled: reminders and results ----

def _remind_hours(user_ids):
    chosen = dict(NotificationPreference.objects.filter(user_id__in=user_ids).values_list("user_id", "remind_hours"))
    return {pk: chosen.get(pk, NotificationPreference._meta.get_field("remind_hours").default) for pk in user_ids}


def send_reminders(now=None):
    """Remind players before their matches and bookings, at the time each one chose. Safe to run often."""
    from bookings.models import Booking
    from matches.models import Match, Participant
    from matches.services import when

    now = now or timezone.now()
    horizon = now + timedelta(hours=24)
    sent = 0
    entries = list(Participant.objects.filter(
        status=Participant.Status.JOINED, match__status=Match.Status.OPEN, match__start__gt=now, match__start__lte=horizon,
    ).select_related("match__stadium", "player"))
    bookings = list(Booking.objects.filter(status=Booking.Status.CONFIRMED, start__gt=now, start__lte=horizon)
                    .filter(Q(match__isnull=True) | Q(match__status=Match.Status.CANCELLED))
                    .select_related("stadium", "player"))
    hours = _remind_hours({e.player_id for e in entries} | {b.player_id for b in bookings})
    for entry in entries:
        match, before = entry.match, hours[entry.player_id]
        if before and match.start - now <= timedelta(hours=before):
            sent += bool(notify(entry.player, K.REMINDER, _match_reminder(match.start - now),
                                f"{match.display_title} في {match.stadium} يوم {when(match)}.", match.get_absolute_url(),
                                key=f"remind-match-{match.pk}-{int(match.start.timestamp())}", event="match.reminder"))
    for booking in bookings:
        before = hours[booking.player_id]
        if before and booking.start - now <= timedelta(hours=before):
            sent += bool(notify(booking.player, K.REMINDER, "لا تنسى حجزك يا كابتن، الملعب ينتظرك ⚽",
                                f"{booking.stadium} بعد {_in(booking.start - now)} — رقم الحجز {booking.reference}.", booking.get_absolute_url(),
                                key=f"remind-booking-{booking.pk}-{int(booking.start.timestamp())}", event="booking.reminder"))
    return sent


def _in(delta):
    minutes = max(int(delta.total_seconds() // 60), 1)
    if minutes < 60:
        return f"{minutes} دقيقة"
    hours = round(minutes / 60)
    return "ساعة" if hours == 1 else ("ساعتين" if hours == 2 else f"{hours} ساعات")


def _match_reminder(delta):
    if delta > timedelta(hours=12):
        return "بكرة موعد الحماس، لا تنسى مباراتك 🔥"
    return f"جهّز حذاءك، مباراتك بعد {_in(delta)} ⚽"


def announce_results(now=None):
    """MVP results once voting closes (announce_mvp is idempotent per match and winner)."""
    from matches.models import Match
    from matches.services import announce_mvp

    now = now or timezone.now()
    closed_after = now - timedelta(hours=settings.MATCH_VOTE_HOURS)
    matches = Match.objects.filter(status=Match.Status.OPEN, end__lte=closed_after, end__gt=closed_after - timedelta(days=3))
    for match in matches:
        announce_mvp(match)
    return len(matches)
