"""Activity alerts: tell scouts when a player they follow has a match or a confirmed session coming up.

Runs only after the change is committed (signals.py uses transaction.on_commit), so rolled-back or failed bookings
never alert anyone. Each alert is an ActivityAlert row with a unique key per event, so repeats are skipped.

Who hears: scouts with the player in a watchlist with alerts on, who have activity alerts on in their scout profile,
and who may still view the player right now (policy.can_view). The player must share that kind of activity; the
venue goes in the text only if they share venues. A cancellation goes only to scouts who got the original alert.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.formats import date_format

from notifications.models import Notification
from notifications.services import notify

from . import policy
from .models import ActivityAlert, ScoutProfile, WatchEntry

log = logging.getLogger(__name__)


def _when(dt):
    local = timezone.localtime(dt)
    hour = local.hour % 12 or 12
    return f"{date_format(local, 'l')} {local:%d/%m} الساعة {hour}:{local:%M} {'ص' if local.hour < 12 else 'م'}"


def _watchers(player, reminders=False):
    """Scouts following ``player`` with alerts on (and reminders on, if asked)."""
    scout_ids = set(WatchEntry.objects.filter(player=player, notify=True).values_list("watchlist__scout_id", flat=True))
    profiles = ScoutProfile.objects.filter(user_id__in=scout_ids, is_active=True, notify_activities=True).select_related("user")
    if reminders:
        profiles = profiles.filter(notify_reminders=True)
    return [p for p in profiles if policy.scout_may_hear(p.user, player)]


def _record(profile, player, kind, object_id, event, starts_at, hours=0):
    try:
        with transaction.atomic():
            ActivityAlert.objects.create(scout=profile.user, player=player, kind=kind, object_id=object_id,
                                         event=event, starts_at=starts_at, hours_before=hours)
        return True
    except IntegrityError:
        return False  # already sent


def _send(profile, player, title, body, kind, object_id, event, hours=0):
    try:
        notify(profile.user, Notification.Kind.SCOUT, title, body, "/scouting/alerts/",
               key=f"scout:{kind}:{object_id}:{player.pk}:{event}:{hours}",
               sms=f"{title}. {body}" if profile.notify_sms else None)
    except Exception:  # an alert must never break the booking or match that caused it
        log.exception("Scout alert failed")


def _details(kind, obj, venue):
    if kind == ActivityAlert.Kind.MATCH:
        place = f" في {obj.stadium.name} ({obj.stadium.city})" if venue else " (المكان ما شاركه اللاعب)"
        return obj.start, f"{obj.display_title}: {_when(obj.start)}{place}."
    place = f" في {obj.stadium.name} ({obj.stadium.city})" if venue else " (المكان ما شاركه اللاعب)"
    return obj.start, f"حصة على ملعب {obj.stadium.get_size_display()}: {_when(obj.start)}{place}."


def activity_started(kind, obj, player):
    """A player joined a match, or got a booking confirmed."""
    matches, sessions, venue = policy.sharing(player)
    if (kind == ActivityAlert.Kind.MATCH and not matches) or (kind == ActivityAlert.Kind.SESSION and not sessions):
        return 0
    if obj.start <= timezone.now():
        return 0
    starts, body = _details(kind, obj, venue)
    name = player.get_full_name() or player.username
    title = "اللاعب اللي تتابعه دخل مباراة جديدة ⚽" if kind == ActivityAlert.Kind.MATCH else "اللاعب اللي تتابعه عنده تدريب قريب 👀"
    body = f"{name} · {body}"
    sent = 0
    for profile in _watchers(player):
        if _record(profile, player, kind, obj.pk, ActivityAlert.Event.NEW, starts):
            _send(profile, player, title, body, kind, obj.pk, ActivityAlert.Event.NEW)
            sent += 1
    return sent


def activity_cancelled(kind, obj, player):
    """The match was cancelled, the player left or was removed, or the booking was cancelled or rejected."""
    told = ActivityAlert.objects.filter(kind=kind, object_id=obj.pk, player=player, event=ActivityAlert.Event.NEW)
    if not told.exists():
        return 0
    name = player.get_full_name() or player.username
    what = "المباراة" if kind == ActivityAlert.Kind.MATCH else "حصة التمرين"
    sent = 0
    for alert in told.select_related("scout"):
        profile = ScoutProfile.objects.filter(user=alert.scout, is_active=True).first()
        if profile is None or not policy.scout_may_hear(alert.scout, player):
            continue
        if _record(profile, player, kind, obj.pk, ActivityAlert.Event.CANCELLED, alert.starts_at):
            _send(profile, player, f"{what} حقت {name} انلغت ❌", f"اللي كانت {_when(alert.starts_at)}.", kind, obj.pk,
                  ActivityAlert.Event.CANCELLED)
            sent += 1
    return sent


def send_reminders(now=None):
    """Reminders before shared activities at the hours in SCOUT_REMINDER_HOURS (e.g. 24 and 3).

    Run it often (every 15 minutes, from cron). For each activity only the nearest reminder is sent, and not when the
    scout first heard about the activity inside that window anyway.
    """
    from bookings.models import Booking
    from matches.models import Match, Participant

    now = now or timezone.now()
    marks = sorted(h for h in settings.SCOUT_REMINDER_HOURS if h > 0)
    if not marks:
        return 0
    sent = 0
    due = ActivityAlert.objects.filter(event=ActivityAlert.Event.NEW, starts_at__gt=now,
                                       starts_at__lte=now + timedelta(hours=marks[-1]))
    for alert in due.select_related("scout", "player"):
        hours = next(h for h in marks if alert.starts_at - now <= timedelta(hours=h))
        if alert.created_at > alert.starts_at - timedelta(hours=hours):
            continue
        kind, player = alert.kind, alert.player
        if kind == ActivityAlert.Kind.MATCH:
            obj = Match.objects.filter(pk=alert.object_id, status=Match.Status.OPEN).select_related("stadium").first()
            still_on = obj is not None and Participant.objects.filter(match=obj, player=player,
                                                                      status=Participant.Status.JOINED).exists()
        else:
            obj = Booking.objects.confirmed().filter(pk=alert.object_id).select_related("stadium").first()
            still_on = obj is not None
        if not still_on:
            continue
        matches, sessions, venue = policy.sharing(player)
        if not (matches if kind == ActivityAlert.Kind.MATCH else sessions):
            continue
        profile = ScoutProfile.objects.filter(user=alert.scout, is_active=True, notify_activities=True,
                                              notify_reminders=True).first()
        if profile is None or not policy.scout_may_hear(alert.scout, player):
            continue
        if not WatchEntry.objects.filter(player=player, notify=True, watchlist__scout=alert.scout).exists():
            continue
        if _record(profile, player, kind, alert.object_id, ActivityAlert.Event.REMINDER, alert.starts_at, hours):
            _, body = _details(kind, obj, venue)
            name = player.get_full_name() or player.username
            _send(profile, player, f"{name} بيلعب بعد أقل من {hours} ساعة ⏰", body, kind, alert.object_id,
                  ActivityAlert.Event.REMINDER, hours)
            sent += 1
    return sent
