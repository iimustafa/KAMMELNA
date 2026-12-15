from datetime import time, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.services import cancel_booking, create_booking
from notifications import sms
from notifications.models import Notification
from stadiums.tests import local, make_stadium, make_user
from teams.balancer import Player, balance

from .models import Match, Participant
from .services import (
    MatchError, check_in, join_match, leave_match, open_match, organizer_cancel, rate_player, remove_player,
    update_match, vote_mvp,
)


class MatchSetup(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.organizer = make_user("org", phone="551000001")
        self.stadium = make_stadium(self.owner, hours=(time(16), time(23)), price_per_hour=Decimal("200"))
        self.day = timezone.localdate() + timedelta(days=2)
        self.booking = create_booking(player=self.organizer, stadium=self.stadium, day=self.day,
                                      start=local(self.day, 20), slot_count=1)

    def open(self, **kw):
        return open_match(booking=self.booking, by=self.organizer, **kw)

    def move_to_past(self, match, hours_ago=1):
        """Shift the match so it ended ``hours_ago`` hours ago."""
        end = timezone.now() - timedelta(hours=hours_ago)
        Match.objects.filter(pk=match.pk).update(start=end - timedelta(hours=1), end=end)
        match.refresh_from_db()
        return match


class OpenAndJoinTests(MatchSetup):
    def test_organizer_is_first_player(self):
        match = self.open(capacity=4)
        self.assertEqual(match.joined_total, 1)
        self.assertEqual(match.spots_left, 3)

    def test_only_own_confirmed_booking(self):
        other = make_user("other")
        with self.assertRaises(MatchError):
            open_match(booking=self.booking, by=other)
        self.open()
        with self.assertRaises(MatchError):
            self.open()

    def test_full_match_goes_to_waiting_list_and_promotes_in_order(self):
        match = self.open(capacity=2)
        p2, p3, p4 = make_user("p2"), make_user("p3", phone="551000003"), make_user("p4")
        self.assertTrue(join_match(match, p2).is_joined)
        third = join_match(match, p3)
        self.assertEqual(third.status, Participant.Status.WAITING)
        self.assertEqual(join_match(match, p4).waiting_position(), 2)
        with override_settings(SMS_BACKEND="locmem", NOTIFY_BY_EMAIL=True, NOTIFY_BY_SMS=True), self.captureOnCommitCallbacks(execute=True):
            sms.outbox.clear()
            promoted = leave_match(match, p2)
        self.assertEqual(promoted.player, p3)
        self.assertEqual(match.participants.get(player=p3).status, Participant.Status.JOINED)
        self.assertEqual(match.participants.get(player=p4).status, Participant.Status.WAITING)
        self.assertTrue(Notification.objects.filter(user=p3, kind=Notification.Kind.WAITLIST, title__contains="ترقيتك").exists())
        self.assertEqual(sms.outbox[-1]["to"], p3.phone)
        self.assertTrue(sms.outbox[-1]["body"].startswith("كملنا: "))

    def test_cannot_join_twice_or_as_owner(self):
        match = self.open()
        with self.assertRaises(MatchError):
            join_match(match, self.organizer)
        with self.assertRaises(MatchError):
            join_match(match, self.owner)

    def test_organizer_cannot_leave(self):
        match = self.open()
        with self.assertRaises(MatchError):
            leave_match(match, self.organizer)

    def test_rejoin_after_leaving(self):
        match = self.open(capacity=4)
        p2 = make_user("p2")
        join_match(match, p2)
        leave_match(match, p2)
        self.assertTrue(join_match(match, p2).is_joined)
        self.assertEqual(match.participants.filter(player=p2).count(), 1)

    def test_cancelling_booking_cancels_match(self):
        match = self.open()
        p2 = make_user("p2")
        join_match(match, p2)
        cancel_booking(self.booking, by=self.organizer)
        match.refresh_from_db()
        self.assertEqual(match.status, Match.Status.CANCELLED)
        self.assertTrue(Notification.objects.filter(user=p2, title="انلغت المباراة").exists())
        with self.assertRaises(MatchError):
            join_match(match, make_user("late"))


class CheckInTests(MatchSetup):
    def test_qr_check_in_window(self):
        match = self.open()
        p2 = make_user("p2")
        entry = join_match(match, p2)
        with self.assertRaises(MatchError):  # too early
            check_in(match, entry.checkin_code, by=self.organizer)
        soon = match.start - timedelta(minutes=30)
        with self.assertRaises(MatchError):  # only the organizer scans
            check_in(match, entry.checkin_code, by=p2, now=soon)
        with self.assertRaises(MatchError):
            check_in(match, "wrong", by=self.organizer, now=soon)
        self.assertIsNotNone(check_in(match, entry.checkin_code, by=self.organizer, now=soon).checked_in_at)


class RatingAndMvpTests(MatchSetup):
    def setUp(self):
        super().setUp()
        self.match = self.open(capacity=6)
        self.p2, self.p3 = make_user("p2"), make_user("p3")
        join_match(self.match, self.p2)
        join_match(self.match, self.p3)

    def test_no_rating_before_the_match_ends(self):
        with self.assertRaises(MatchError):
            rate_player(self.match, rater=self.p2, rated=self.p3, score=4)

    def test_rating_rules(self):
        match = self.move_to_past(self.match)
        with self.assertRaisesMessage(MatchError, "نفسك"):
            rate_player(match, rater=self.p2, rated=self.p2, score=5)
        outsider = make_user("outsider")
        with self.assertRaises(MatchError):
            rate_player(match, rater=outsider, rated=self.p3, score=5)
        with self.assertRaises(MatchError):
            rate_player(match, rater=self.p2, rated=outsider, score=5)
        rate_player(match, rater=self.p2, rated=self.p3, score=4, comment="ممتاز")
        with self.assertRaisesMessage(MatchError, "من قبل"):
            rate_player(match, rater=self.p2, rated=self.p3, score=3)
        self.assertTrue(Notification.objects.filter(user=self.p3, kind=Notification.Kind.RATING).exists())

    def test_no_show_player_cannot_rate(self):
        match = self.move_to_past(self.match)
        match.participants.filter(player=self.p2).update(no_show=True)
        with self.assertRaises(MatchError):
            rate_player(match, rater=self.p2, rated=self.p3, score=4)

    def test_window_closes(self):
        match = self.move_to_past(self.match, hours_ago=49)
        with self.assertRaises(MatchError):
            vote_mvp(match, voter=self.p2, nominee=self.p3)

    def test_mvp_vote_once_and_results_after_close(self):
        match = self.move_to_past(self.match)
        vote_mvp(match, voter=self.p2, nominee=self.p3)
        vote_mvp(match, voter=self.organizer, nominee=self.p3)
        vote_mvp(match, voter=self.p3, nominee=self.p2)
        with self.assertRaises(MatchError):
            vote_mvp(match, voter=self.p2, nominee=self.organizer)
        with self.assertRaises(MatchError):
            vote_mvp(match, voter=self.organizer, nominee=self.organizer)
        # Two nominations, one notification (idempotent key).
        self.assertEqual(Notification.objects.filter(user=self.p3, kind=Notification.Kind.MVP).count(), 1)
        self.assertEqual(match.mvp_winners(), [])  # still open
        match = self.move_to_past(match, hours_ago=49)
        self.assertEqual(match.mvp_winners(), [(self.p3, 2)])


class MatchViewTests(MatchSetup):
    def test_list_and_detail(self):
        match = self.open(title="مباراة الخميس")
        response = self.client.get(reverse("matches:list"))
        self.assertContains(response, "مباراة الخميس")
        self.assertContains(self.client.get(match.get_absolute_url()), "مباراة الخميس")

    def test_join_and_leave_views(self):
        match = self.open()
        p2 = make_user("p2")
        self.client.force_login(p2)
        self.client.post(reverse("matches:join", args=[match.pk]))
        self.assertTrue(match.participants.filter(player=p2, status=Participant.Status.JOINED).exists())
        self.client.post(reverse("matches:leave", args=[match.pk]))
        self.assertTrue(match.participants.filter(player=p2, status=Participant.Status.LEFT).exists())

    def test_join_requires_login(self):
        match = self.open()
        response = self.client.post(reverse("matches:join", args=[match.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)


class OrganizerToolsTests(MatchSetup):
    def setUp(self):
        super().setUp()
        self.match = self.open(capacity=4)
        self.p2, self.p3, self.p4 = make_user("p2"), make_user("p3"), make_user("p4")
        self.w1, self.w2 = make_user("w1"), make_user("w2")
        for player in (self.p2, self.p3, self.p4, self.w1, self.w2):
            join_match(self.match, player)

    def status(self, player):
        return Participant.objects.get(match=self.match, player=player).status

    def edit(self, by=None, **kw):
        data = {"title": "ودية", "level": "any", "capacity": 4, "fee": Decimal("0"), "description": ""}
        data.update(kw)
        return update_match(self.match, by=by or self.organizer, **data)

    def test_raising_capacity_promotes_waiting_in_order(self):
        _, promoted = self.edit(capacity=5)
        self.assertEqual([e.player for e in promoted], [self.w1])
        self.assertEqual(self.status(self.w2), Participant.Status.WAITING)
        self.match.refresh_from_db()
        self.assertEqual((self.match.capacity, self.match.title), (5, "ودية"))

    def test_capacity_below_joined_rejected(self):
        with self.assertRaises(MatchError):
            self.edit(capacity=3)

    def test_only_organizer_can_edit(self):
        with self.assertRaises(MatchError):
            self.edit(by=self.p2, capacity=6)

    def test_no_edits_after_start(self):
        self.move_to_past(self.match)
        with self.assertRaises(MatchError):
            self.edit(capacity=6)

    def test_remove_joined_player_promotes_first_waiting(self):
        entry = Participant.objects.get(match=self.match, player=self.p2)
        remove_player(self.match, entry, by=self.organizer)
        self.assertEqual(self.status(self.p2), Participant.Status.REMOVED)
        self.assertEqual(self.status(self.w1), Participant.Status.JOINED)
        self.assertTrue(Notification.objects.filter(user=self.p2, title="انشلت من المباراة").exists())

    def test_removed_player_cannot_rejoin(self):
        remove_player(self.match, Participant.objects.get(match=self.match, player=self.p2), by=self.organizer)
        with self.assertRaises(MatchError):
            join_match(self.match, self.p2)

    def test_remove_waiting_player_promotes_nobody(self):
        remove_player(self.match, Participant.objects.get(match=self.match, player=self.w1), by=self.organizer)
        self.assertEqual(self.status(self.w2), Participant.Status.WAITING)
        self.assertEqual(self.match.joined().count(), 4)

    def test_cannot_remove_self_or_as_player(self):
        with self.assertRaises(MatchError):
            remove_player(self.match, Participant.objects.get(match=self.match, player=self.organizer), by=self.organizer)
        with self.assertRaises(MatchError):
            remove_player(self.match, Participant.objects.get(match=self.match, player=self.p3), by=self.p2)

    def test_organizer_cancel_keeps_booking_and_notifies(self):
        organizer_cancel(self.match, by=self.organizer, reason="ما كمل العدد")
        self.match.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertEqual(self.match.status, Match.Status.CANCELLED)
        self.assertTrue(self.booking.is_confirmed)
        self.assertTrue(Notification.objects.filter(user=self.p2, title="انلغت المباراة").exists())
        with self.assertRaises(MatchError):
            join_match(self.match, make_user("late"))

    def test_views(self):
        self.client.force_login(self.organizer)
        url = reverse("matches:edit", args=[self.match.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"title": "جديدة", "level": "any", "capacity": 6, "fee": 10, "description": ""})
        self.assertEqual(self.match.joined().count(), 6)
        entry = Participant.objects.get(match=self.match, player=self.p2)
        self.client.post(reverse("matches:remove", args=[self.match.pk, entry.pk]))
        self.assertEqual(self.status(self.p2), Participant.Status.REMOVED)
        self.client.post(reverse("matches:cancel", args=[self.match.pk]), {"reason": "مطر"})
        self.match.refresh_from_db()
        self.assertEqual((self.match.status, self.match.cancel_reason), (Match.Status.CANCELLED, "مطر"))

    def test_qr_is_a_standalone_svg(self):
        self.client.force_login(self.p2)
        response = self.client.get(reverse("matches:qr", args=[self.match.pk]))
        self.assertEqual(response["Content-Type"], "image/svg+xml")
        self.assertIn(b'xmlns="http://www.w3.org/2000/svg"', response.content)

    def test_views_reject_other_players(self):
        self.client.force_login(self.p2)
        self.assertEqual(self.client.get(reverse("matches:edit", args=[self.match.pk])).status_code, 403)
        self.client.post(reverse("matches:cancel", args=[self.match.pk]))
        self.match.refresh_from_db()
        self.assertTrue(self.match.is_open)


class BalancerTests(TestCase):
    def test_even_sides(self):
        skills = [5, 5, 4, 4, 3, 3, 2, 2, 1, 1]
        players = [Player(key=i, name=str(i), skill=s, rating=None, ratings_count=0, position="mid") for i, s in enumerate(skills)]
        a, b, gap = balance(players)
        self.assertEqual(len(a.players), 5)
        self.assertEqual(len(b.players), 5)
        self.assertEqual(a.total, b.total)
        self.assertEqual(gap, 0)

    def test_goalkeepers_split(self):
        players = [Player(key=i, name=str(i), skill=3, rating=None, ratings_count=0, position="gk" if i < 2 else "fwd")
                   for i in range(8)]
        a, b, _ = balance(players, priority="positions")
        self.assertEqual(a.count("gk"), 1)
        self.assertEqual(b.count("gk"), 1)

    def test_odd_count_differs_by_one(self):
        players = [Player(key=i, name=str(i), skill=3, rating=None, ratings_count=0, position="") for i in range(7)]
        a, b, _ = balance(players)
        self.assertEqual(abs(len(a.players) - len(b.players)), 1)

    def test_ratings_shift_strength(self):
        rated = Player(key=1, name="a", skill=3, rating=5.0, ratings_count=10, position="")
        unrated = Player(key=2, name="b", skill=3, rating=None, ratings_count=0, position="")
        self.assertGreater(rated.strength, unrated.strength)


class ReopenCancelledMatchTests(MatchSetup):
    """A booking whose match was cancelled can be opened as a match again."""

    def setUp(self):
        super().setUp()
        self.match = self.open(title="القديمة", capacity=4)
        self.p2, self.p3, self.p4 = make_user("p2"), make_user("p3"), make_user("p4")
        join_match(self.match, self.p2)
        join_match(self.match, self.p3)
        remove_player(self.match, self.match.participants.get(player=self.p3), by=self.organizer)
        organizer_cancel(self.match, by=self.organizer, reason="ما كمل العدد")

    def test_reopen_starts_fresh_on_the_same_match(self):
        reopened = self.open(title="الجديدة", capacity=6, fee=Decimal("15"))
        self.assertEqual(reopened.pk, self.match.pk)  # same link the players were sent
        self.assertTrue(reopened.is_open)
        self.assertEqual(reopened.cancel_reason, "")
        self.assertEqual((reopened.title, reopened.capacity, reopened.fee), ("الجديدة", 6, Decimal("15")))
        self.assertEqual(list(reopened.participants.values_list("player", flat=True)), [self.organizer.pk])
        # Old players, even the removed one, can join the new match.
        self.assertTrue(join_match(reopened, self.p2).is_joined)
        self.assertTrue(join_match(reopened, self.p3).is_joined)

    def test_open_match_still_cannot_be_opened_twice(self):
        self.open()
        with self.assertRaisesMessage(MatchError, "مفتوح كمباراة من قبل"):
            self.open()

    def test_cancelled_booking_cannot_be_reopened(self):
        cancel_booking(self.booking, by=self.organizer)
        with self.assertRaises(MatchError):
            self.open()

    def test_listed_as_bookable_again(self):
        from .services import bookable_for_match

        self.assertIn(self.booking, bookable_for_match(self.organizer))
        self.open()
        self.assertNotIn(self.booking, bookable_for_match(self.organizer))

    def test_stays_on_the_organizers_schedule(self):
        from player.stats import upcoming

        rows = upcoming(self.organizer)
        self.assertIn(self.booking, [r.get("booking") for r in rows])

    def test_pages(self):
        self.client.force_login(self.organizer)
        page = self.client.get(self.booking.get_absolute_url())
        self.assertContains(page, "المباراة انلغت")
        self.assertContains(page, reverse("matches:open", args=[self.booking.reference]))
        self.assertContains(self.client.get(reverse("matches:choose")), self.booking.reference)
        response = self.client.post(reverse("matches:open", args=[self.booking.reference]), {
            "title": "رجعت", "level": "any", "capacity": 8, "fee": 10, "description": "",
        })
        self.assertRedirects(response, self.match.get_absolute_url())
        self.match.refresh_from_db()
        self.assertTrue(self.match.is_open)
        self.assertContains(self.client.get(self.booking.get_absolute_url()), "مفتوح كمباراة")
