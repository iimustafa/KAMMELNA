"""Keep wallet cards current: after a change that can alter a card is committed, re-sync that player.

Only players who already have a card are touched, and syncing never raises, so these can't break a save.
"""
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import Profile, User
from bookings.models import Booking
from matches.models import Match, Participant, PlayerRating

from .models import WalletPass


def _later(user_ids):
    ids = set(WalletPass.objects.filter(user_id__in=set(user_ids)).values_list("user_id", flat=True))
    if not ids:
        return

    def run():
        from . import services

        for user in User.objects.filter(pk__in=ids).select_related("profile"):
            services.sync(user)

    transaction.on_commit(run)


@receiver(post_save, sender=User)
def user_saved(sender, instance, update_fields=None, **kwargs):
    if update_fields and set(update_fields) <= {"last_login", "password"}:
        return  # logging in doesn't change the card
    _later([instance.pk])


@receiver(post_save, sender=Profile)
def profile_saved(sender, instance, **kwargs):
    _later([instance.user_id])


@receiver(post_save, sender=PlayerRating)
def rating_saved(sender, instance, **kwargs):
    _later([instance.rated_id])


@receiver(post_save, sender=Participant)
def entry_saved(sender, instance, **kwargs):
    _later([instance.player_id])


@receiver(post_save, sender=Booking)
def booking_saved(sender, instance, **kwargs):
    _later([instance.player_id])


@receiver(post_save, sender=Match)
def match_saved(sender, instance, **kwargs):
    _later(instance.participants.values_list("player_id", flat=True))
