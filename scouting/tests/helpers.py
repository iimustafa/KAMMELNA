from datetime import date, time, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from scouting import services
from scouting.models import PlayerPrivacy, ScoutProfile, Watchlist
from stadiums.tests import local, make_stadium, make_user

ADULT_DOB = date(2000, 5, 1)


def make_player(name, *, dob=ADULT_DOB, city="الرياض", position="fwd", first_name="", **privacy):
    user = make_user(name, first_name=first_name or name)
    user.profile.date_of_birth = dob
    user.profile.city = city
    user.profile.position = position
    user.profile.save()
    if privacy:
        PlayerPrivacy.objects.update_or_create(user=user, defaults=privacy)
    return user


def make_scout(name, verified=True):
    """A scout account. Scouts are verified on creation; ``verified=False`` simulates staff withdrawing it."""
    user = make_user(name, User.Role.SCOUT)
    profile = services.activate(user, display_name=f"كشّاف {name}", organization="نادي الاختبار", experience="١٠ سنوات")
    if not verified:
        ScoutProfile.objects.filter(pk=profile.pk).update(verification=ScoutProfile.Verification.REJECTED)
    return user


def open_all(player, **extra):
    """Player shares everything, with any scout."""
    data = dict(discoverable=True, share_matches=True, share_sessions=True, share_venue=True)
    data.update(extra)
    PlayerPrivacy.objects.update_or_create(user=player, defaults=data)


class ScoutCase(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.stadium = make_stadium(self.owner, name="ملعب الكشافة", hours=(time(8), time(23)), price_per_hour=Decimal("200"))
        self.scout = make_scout("scout1", verified=True)
        self.player = make_player("p1", first_name="أحمد")
        open_all(self.player)
        self.watchlist = Watchlist.objects.get(scout=self.scout)

    def day(self, days=2):
        return timezone.localdate() + timedelta(days=days)

    def book(self, player=None, days=2, hour=18, approval=False):
        from bookings.services import create_booking

        if approval != self.stadium.requires_approval:
            self.stadium.requires_approval = approval
            self.stadium.save(update_fields=["requires_approval"])
        day = self.day(days)
        return create_booking(player=player or self.player, stadium=self.stadium, day=day, start=local(day, hour), slot_count=1)
