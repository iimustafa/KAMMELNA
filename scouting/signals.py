"""Connect activity alerts to matches and bookings without changing their services.

Signals catch every path that changes a participant or booking (join, waiting-list promotion, leave, removal,
cancellation, owner accept/reject). The alert work is deferred with transaction.on_commit, so it only runs when
the change was actually saved.
"""
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from bookings.models import Booking
from matches.models import Match, Participant

from . import alerts
from .models import ActivityAlert


@receiver(post_save, sender=Participant, dispatch_uid="scout_participant")
def participant_changed(sender, instance, **kwargs):
    entry_pk = instance.pk

    def run():
        entry = Participant.objects.select_related("match__stadium", "player__profile").filter(pk=entry_pk).first()
        if entry is None:
            return
        if entry.status == Participant.Status.JOINED and entry.match.status == Match.Status.OPEN:
            alerts.activity_started(ActivityAlert.Kind.MATCH, entry.match, entry.player)
        elif entry.status in (Participant.Status.LEFT, Participant.Status.REMOVED):
            alerts.activity_cancelled(ActivityAlert.Kind.MATCH, entry.match, entry.player)

    transaction.on_commit(run)


@receiver(post_save, sender=Match, dispatch_uid="scout_match")
def match_changed(sender, instance, **kwargs):
    if instance.status != Match.Status.CANCELLED:
        return
    match_pk = instance.pk

    def run():
        match = Match.objects.select_related("stadium").filter(pk=match_pk).first()
        if match is None:
            return
        told = ActivityAlert.objects.filter(kind=ActivityAlert.Kind.MATCH, object_id=match.pk,
                                            event=ActivityAlert.Event.NEW).values_list("player", flat=True).distinct()
        from accounts.models import User

        for player in User.objects.filter(pk__in=list(told)):
            alerts.activity_cancelled(ActivityAlert.Kind.MATCH, match, player)

    transaction.on_commit(run)


@receiver(post_save, sender=Booking, dispatch_uid="scout_booking")
def booking_changed(sender, instance, **kwargs):
    booking_pk = instance.pk

    def run():
        booking = Booking.objects.select_related("stadium", "player__profile").filter(pk=booking_pk).first()
        if booking is None:
            return
        if booking.status == Booking.Status.CONFIRMED:
            if not hasattr(booking, "match") or booking.match.status == Match.Status.CANCELLED:
                alerts.activity_started(ActivityAlert.Kind.SESSION, booking, booking.player)
        elif booking.status in (Booking.Status.CANCELLED, Booking.Status.REJECTED):
            alerts.activity_cancelled(ActivityAlert.Kind.SESSION, booking, booking.player)

    transaction.on_commit(run)
