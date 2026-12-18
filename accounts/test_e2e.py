"""End-to-end scenarios across several accounts, driven through the real pages (views), not the services.

Scenario A: a player books a stadium that needs approval, the owner accepts it, both sides see it, the slot is taken.
Scenario B: a player opens a match from their booking, others join until it is full, one waits, a player leaves,
the first in line is promoted and notified, and the organizer manages the list.
The other scenarios (teams and tournaments, scouts, the marketplace, professionals, the player area) are covered by
their apps' own flow tests; see docs/QA_REPORT.md.
"""
from datetime import time, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from matches.models import Match, Participant
from notifications.models import Notification
from stadiums.tests import local, make_stadium

from .models import User
from .tests import make_user


@override_settings(NOTIFY_BY_EMAIL=False, NOTIFY_BY_SMS=False, WEBPUSH_VAPID_PRIVATE_KEY="")
class ScenarioABookingTests(TestCase):
    def setUp(self):
        self.owner = make_user("e2e_owner", role=User.Role.STADIUM_OWNER)
        self.player = make_user("e2e_player")
        self.rival = make_user("e2e_rival")
        self.stadium = make_stadium(self.owner, hours=(time(16), time(23)), requires_approval=True,
                                    price_per_hour=Decimal("250"))
        self.day = timezone.localdate() + timedelta(days=3)
        self.start = local(self.day, 20)

    def request_slot(self, user):
        self.client.force_login(user)
        with self.captureOnCommitCallbacks(execute=True):  # notifications go out after the commit, as in production
            return self.client.post(reverse("bookings:new", args=[self.stadium.pk]), {
            "date": self.day.isoformat(), "start": self.start.isoformat(), "slots": 1,
        })

    def test_request_accept_notify_and_availability(self):
        # The player finds the stadium and its schedule.
        self.client.force_login(self.player)
        self.assertContains(self.client.get(reverse("stadiums:list")), self.stadium.name)
        self.assertEqual(self.client.get(self.stadium.get_absolute_url() + f"?date={self.day}").status_code, 200)

        # The request waits for the owner, who is told about it.
        self.request_slot(self.player)
        booking = Booking.objects.get(player=self.player)
        self.assertTrue(booking.is_pending)
        self.assertTrue(Notification.objects.filter(user=self.owner).exists())

        # The owner sees it and accepts it.
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("owner:bookings")), booking.reference)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("owner:booking_action", args=[booking.reference, "accept"]))
        booking.refresh_from_db()
        self.assertFalse(booking.is_pending)
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)

        # The player is notified with the confirmed event and sees the confirmed booking.
        self.assertTrue(Notification.objects.filter(user=self.player, event="booking.confirmed").exists())
        self.client.force_login(self.player)
        self.assertContains(self.client.get(reverse("bookings:mine")), booking.reference)

        # The slot is no longer available to anyone else.
        self.request_slot(self.rival)
        self.assertFalse(Booking.objects.filter(player=self.rival).exists())

    def test_strangers_cannot_act_on_the_booking(self):
        self.request_slot(self.player)
        booking = Booking.objects.get(player=self.player)
        other_owner = make_user("e2e_other_owner", role=User.Role.STADIUM_OWNER)
        self.client.force_login(other_owner)
        response = self.client.post(reverse("owner:booking_action", args=[booking.reference, "accept"]))
        self.assertIn(response.status_code, (403, 404))
        self.client.force_login(self.rival)
        self.assertIn(self.client.get(booking.get_absolute_url()).status_code, (403, 404))
        self.client.post(reverse("bookings:cancel", args=[booking.reference]))
        booking.refresh_from_db()
        self.assertTrue(booking.is_pending)  # untouched


@override_settings(NOTIFY_BY_EMAIL=False, NOTIFY_BY_SMS=False, WEBPUSH_VAPID_PRIVATE_KEY="")
class ScenarioBOpenMatchTests(TestCase):
    def setUp(self):
        self.owner = make_user("m_owner", role=User.Role.STADIUM_OWNER)
        self.host = make_user("m_host")
        self.players = [make_user(f"m_p{i}") for i in range(1, 6)]
        self.stadium = make_stadium(self.owner, hours=(time(16), time(23)))
        day = timezone.localdate() + timedelta(days=2)
        self.client.force_login(self.host)
        self.client.post(reverse("bookings:new", args=[self.stadium.pk]), {
            "date": day.isoformat(), "start": local(day, 19).isoformat(), "slots": 1,
        })
        self.booking = Booking.objects.get(player=self.host)
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

    def test_full_open_match_flow(self):
        # The host opens the booking as a match for 4 players.
        response = self.client.post(reverse("matches:open", args=[self.booking.reference]), {
            "title": "خماسي الخميس", "level": "any", "capacity": 4, "fee": 0, "description": "",
        })
        match = Match.objects.get(booking=self.booking)
        self.assertRedirects(response, match.get_absolute_url(), fetch_redirect_response=False)
        joined = lambda: set(match.participants.filter(status=Participant.Status.JOINED).values_list("player__username", flat=True))
        self.assertIn("m_host", joined())

        # Players join until it is full; the next one waits.
        for user in self.players[:3]:
            self.client.force_login(user)
            self.client.post(reverse("matches:join", args=[match.pk]))
        self.assertEqual(len(joined()), 4)
        late = self.players[3]
        self.client.force_login(late)
        self.client.post(reverse("matches:join", args=[match.pk]))
        self.assertTrue(match.participants.filter(player=late, status=Participant.Status.WAITING).exists())

        # Joining twice changes nothing.
        self.client.post(reverse("matches:join", args=[match.pk]))
        self.assertEqual(match.participants.filter(player=late).count(), 1)

        # A player leaves: the first in line is promoted and told.
        leaver = self.players[0]
        self.client.force_login(leaver)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("matches:leave", args=[match.pk]))
        self.assertIn(late.username, joined())
        self.assertNotIn(leaver.username, joined())
        self.assertTrue(Notification.objects.filter(user=late).exists())

        # Only the organizer manages the list.
        target = match.participants.get(player=self.players[1])
        self.client.force_login(self.players[2])
        self.client.post(reverse("matches:remove", args=[match.pk, target.pk]))
        self.assertIn(self.players[1].username, joined())
        self.client.force_login(self.host)
        self.client.post(reverse("matches:remove", args=[match.pk, target.pk]))
        self.assertNotIn(self.players[1].username, joined())

    def test_scout_and_owner_cannot_join(self):
        self.client.post(reverse("matches:open", args=[self.booking.reference]), {
            "title": "", "level": "any", "capacity": 6, "fee": 0, "description": "",
        })
        match = Match.objects.get(booking=self.booking)
        scout = make_user("m_scout", role=User.Role.SCOUT)
        self.client.force_login(scout)
        self.client.post(reverse("matches:join", args=[match.pk]))
        self.client.force_login(self.owner)
        self.client.post(reverse("matches:join", args=[match.pk]))
        self.assertFalse(match.participants.filter(player__in=[scout, self.owner]).exists())
