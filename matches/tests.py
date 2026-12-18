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
from teams.balancer import Player, Side, balance, balance_teams, recommendations, score, team_options

from .models import Match, Participant
from .services import (
    MatchError, check_in, clear_sides, join_match, leave_match, open_match, organizer_cancel, rate_player,
    remove_player, save_sides, update_match, vote_mvp,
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
        self.assertTrue(Notification.objects.filter(user=p3, kind=Notification.Kind.WAITLIST, title__contains="طلعت من الدكة للملعب").exists())
        self.assertEqual(sms.outbox[-1]["to"], p3.phone)
        self.assertTrue(sms.outbox[-1]["body"].startswith("تقسيمة: "))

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
        self.assertTrue(Notification.objects.filter(user=p2, title__contains="المباراة انلغت").exists())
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
        self.assertTrue(Notification.objects.filter(user=self.p2, body__contains="المنظم شالك من").exists())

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
        self.assertTrue(Notification.objects.filter(user=self.p2, title__contains="المباراة انلغت").exists())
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


def squad(n, positions=("gk", "def", "mid", "fwd"), skills=(5, 4, 3, 2, 1)):
    return [Player(key=i, name=f"p{i}", skill=skills[i % len(skills)], rating=None, ratings_count=0,
                   position=positions[i % len(positions)] if positions else "") for i in range(n)]


class MultiTeamBalancerTests(TestCase):
    def test_team_options(self):
        self.assertEqual(team_options(3), [])
        self.assertEqual(team_options(4), [2])
        self.assertEqual(team_options(9), [2, 3])
        self.assertEqual(team_options(12), [2, 3, 4])

    def test_every_player_placed_once_in_n_teams(self):
        players = squad(22)
        for n in (2, 3, 4):
            sides = balance_teams(players, n)
            self.assertEqual(len(sides), n)
            keys = sorted(p.key for s in sides for p in s.players)
            self.assertEqual(keys, list(range(22)))
            sizes = [len(s.players) for s in sides]
            self.assertLessEqual(max(sizes) - min(sizes), 1)

    def test_keepers_spread_over_teams(self):
        players = squad(12, positions=("gk", "mid", "fwd"))  # 4 keepers
        sides = balance_teams(players, 4, priority="positions")
        self.assertEqual([s.count("gk") for s in sides], [1, 1, 1, 1])

    def test_deterministic_without_seed(self):
        players = squad(14)
        first = [[p.key for p in s.players] for s in balance_teams(players, 2)]
        again = [[p.key for p in s.players] for s in balance_teams(players, 2)]
        self.assertEqual(first, again)

    def test_missing_ratings_and_positions_still_split(self):
        players = squad(9, positions=None)
        sides = balance_teams(players, 3)
        self.assertEqual(sorted(len(s.players) for s in sides), [3, 3, 3])
        kinds = [t["kind"] for t in recommendations(sides)]
        self.assertIn("positions", kinds)
        self.assertEqual(kinds[-1], "why")

    def test_score_perfect_and_poor(self):
        even = balance_teams(squad(10), 2)
        self.assertGreaterEqual(score(even)["value"], 90)
        strong = [Player(key=i, name=str(i), skill=5, rating=None, ratings_count=0, position="mid") for i in range(4)]
        weak = [Player(key=10 + i, name=str(i), skill=1, rating=None, ratings_count=0, position="mid") for i in range(4)]
        lopsided = score([Side("A", strong, "A"), Side("B", weak, "B")])
        self.assertLess(lopsided["value"], 50)
        self.assertGreater(lopsided["gap_percent"], 50)

    def test_swap_tip_for_lopsided_split(self):
        strong = [Player(key=i, name=f"s{i}", skill=5, rating=None, ratings_count=0, position="mid") for i in range(3)]
        weak = [Player(key=10 + i, name=f"w{i}", skill=1, rating=None, ratings_count=0, position="mid") for i in range(3)]
        tips = recommendations([Side("A", strong, "A"), Side("B", weak, "B")])
        self.assertIn("swap", [t["kind"] for t in tips])

    def test_keeper_tip_names_waiting_keeper(self):
        sides = balance_teams(squad(8, positions=("mid", "fwd")), 2)
        waiting = [Player(key=99, name="حارسنا", skill=3, rating=None, ratings_count=0, position="gk")]
        tips = recommendations(sides, waiting)
        self.assertTrue(any(t["kind"] == "keeper" and "حارسنا" in t["text"] for t in tips))


class BalanceViewTests(MatchSetup):
    def setUp(self):
        super().setUp()
        self.match = self.open(capacity=10)
        self.players = [make_user(f"b{i}", phone=f"55200000{i}") for i in range(5)]
        for user in self.players:
            join_match(self.match, user)
        self.url = reverse("matches:balance", args=[self.match.pk])
        self.client.force_login(self.organizer)

    def draft(self):
        return self.client.session.get(f"balance:{self.match.pk}")

    def test_first_view_suggests_without_saving(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["state"], "suggested")
        self.assertFalse(self.match.participants.exclude(side="").exists())

    def test_generate_keeps_draft_until_confirm(self):
        self.client.post(self.url, {"action": "generate", "teams": "2", "priority": "level"})
        draft = self.draft()
        self.assertEqual(len(draft["groups"]), 2)
        self.assertFalse(self.match.participants.exclude(side="").exists())
        self.assertEqual(self.client.get(self.url).context["state"], "draft")
        self.client.post(self.url, {"action": "confirm"})
        self.assertIsNone(self.draft())
        sides = set(self.match.participants.filter(status=Participant.Status.JOINED).values_list("side", flat=True))
        self.assertEqual(sides, {"A", "B"})
        self.assertEqual(self.client.get(self.url).context["state"], "confirmed")

    def test_three_teams_need_nine_players(self):
        self.client.post(self.url, {"action": "generate", "teams": "3"})
        self.assertEqual(len(self.draft()["groups"]), 2)  # 6 players: 3 teams not offered, falls back to 2

    def test_move_and_no_empty_team(self):
        self.client.post(self.url, {"action": "generate", "teams": "2"})
        groups = self.draft()["groups"]
        entry = groups[0][0]
        self.client.post(self.url, {"action": "move", "entry": entry, "to": 1})
        self.assertIn(entry, self.draft()["groups"][1])
        # emptying a team is refused
        while len(self.draft()["groups"][0]) > 1:
            self.client.post(self.url, {"action": "move", "entry": self.draft()["groups"][0][0], "to": 1})
        last = self.draft()["groups"][0][0]
        self.client.post(self.url, {"action": "move", "entry": last, "to": 1})
        self.assertEqual(self.draft()["groups"][0], [last])

    def test_regenerate_and_reset(self):
        self.client.post(self.url, {"action": "generate", "teams": "2"})
        self.client.post(self.url, {"action": "confirm"})
        self.client.post(self.url, {"action": "regenerate", "teams": "2"})
        self.assertIsNotNone(self.draft())
        self.client.post(self.url, {"action": "reset"})
        self.assertIsNone(self.draft())
        self.assertFalse(self.match.participants.exclude(side="").exists())

    def test_stale_draft_dropped_when_roster_changes(self):
        self.client.post(self.url, {"action": "generate", "teams": "2"})
        join_match(self.match, make_user("late", phone="552000099"))
        self.assertEqual(self.client.get(self.url).context["state"], "suggested")
        self.assertIsNone(self.draft())

    def test_player_can_view_but_not_change(self):
        self.client.force_login(self.players[0])
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url, {"action": "generate"}).status_code, 403)

    def test_outsider_forbidden(self):
        self.client.force_login(make_user("outsider", phone="552000088"))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_too_few_players(self):
        match_players = self.match.participants.filter(status=Participant.Status.JOINED).exclude(player=self.organizer)
        for entry in list(match_players)[:3]:
            leave_match(self.match, entry.player)
        response = self.client.get(self.url)
        self.assertEqual(response.context["state"], "")
        self.assertEqual(response.context["options"], [])

    def test_save_sides_validation(self):
        joined = list(self.match.participants.filter(status=Participant.Status.JOINED))
        with self.assertRaises(MatchError):
            save_sides(self.match, {e.pk: "A" for e in joined}, by=self.organizer)  # one team only
        with self.assertRaises(MatchError):
            save_sides(self.match, {e.pk: "A" for e in joined[1:]}, by=self.organizer)  # someone missing
        with self.assertRaises(MatchError):
            save_sides(self.match, {e.pk: "AB"[i % 2] for i, e in enumerate(joined)}, by=self.players[0])
        save_sides(self.match, {e.pk: "ABCD"[i % 3] for i, e in enumerate(joined)}, by=self.organizer)
        self.assertEqual(set(self.match.participants.values_list("side", flat=True)), {"A", "B", "C"})
        clear_sides(self.match, by=self.organizer)
        self.assertFalse(self.match.participants.exclude(side="").exists())

    def test_detail_shows_confirmed_teams(self):
        self.client.post(self.url, {"action": "generate", "teams": "2"})
        self.client.post(self.url, {"action": "confirm"})
        response = self.client.get(self.match.get_absolute_url())
        self.assertContains(response, "الفريق الأول")
        self.assertContains(response, "الفريق الثاني")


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
