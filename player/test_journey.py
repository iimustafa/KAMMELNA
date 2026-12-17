"""Phase 7: passport privacy, statistics from real records, achievements, match history, dashboards."""
from datetime import date, time, timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile, User
from bookings.services import create_booking
from matches.models import Match, MvpVote, Participant
from matches.services import cancel_match, join_match, open_match, rate_player, vote_mvp
from notifications.models import Notification, NotificationPreference
from stadiums.tests import local, make_stadium, make_user
from teams.models import Membership
from teams.services import create_team
from tournaments import services as cup
from tournaments.models import Fixture, Tournament
from tournaments.test_results import FourTeamCase, squad
from wallet.models import WalletPass

from . import achievements, journey, privacy
from .models import Achievement


def goal(side, player, assist=None, kind="goal"):
    return {"kind": kind, "side": side, "player": player.pk, "assist": assist.pk if assist else None, "minute": 10}


class MatchCase(TestCase):
    """A player who opened a match from their booking, and a mate who joined it."""

    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("ali", first_name="محمد")
        self.mate = make_user("mate")
        self.stranger = make_user("stranger")
        self.stadium = make_stadium(self.owner, hours=(time(16), time(23)), price_per_hour=Decimal("200"))
        day = timezone.localdate() + timedelta(days=1)
        booking = create_booking(player=self.player, stadium=self.stadium, day=day, start=local(day, 20), slot_count=1)
        self.match = open_match(booking=booking, by=self.player, capacity=10)
        join_match(self.match, self.mate)

    def finish(self, match=None, hours_ago=1):
        match = match or self.match
        end = timezone.now() - timedelta(hours=hours_ago)
        Match.objects.filter(pk=match.pk).update(start=end - timedelta(hours=1), end=end)
        match.refresh_from_db()
        return match

    def passport(self, user=None, viewer=None):
        if viewer:
            self.client.force_login(viewer)
        else:
            self.client.logout()
        return self.client.get(reverse("passport", args=[(user or self.player).username]))


# ---- Passport and privacy ----------------------------------------------------------------------------------------

class PassportPrivacyTests(MatchCase):
    def set(self, **fields):
        Profile.objects.filter(user=self.player).update(**fields)
        self.player.profile.refresh_from_db()

    def test_public_by_default(self):
        response = self.passport()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PLAYER PASSPORT")
        self.assertContains(response, "مرات MVP")

    def test_members_only_asks_visitors_to_log_in(self):
        self.set(passport_visibility=Profile.Visibility.MEMBERS)
        response = self.passport()
        self.assertContains(response, "سجّل دخولك")
        self.assertNotContains(response, "مرات MVP")
        self.assertContains(self.passport(viewer=self.stranger), "PLAYER PASSPORT")

    def test_private_passport_is_only_for_the_player_and_staff(self):
        self.set(passport_visibility=Profile.Visibility.PRIVATE)
        self.assertEqual(self.passport(viewer=self.stranger).status_code, 403)
        self.assertNotContains(self.passport(), "PLAYER PASSPORT", status_code=403)
        self.assertContains(self.passport(viewer=self.player), "PLAYER PASSPORT")
        staff = make_user("admin1")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        staff.refresh_from_db()
        self.assertContains(self.passport(viewer=staff), "PLAYER PASSPORT")

    def test_minor_is_never_public(self):
        self.set(date_of_birth=timezone.localdate() - timedelta(days=365 * 15))
        self.assertTrue(privacy.is_minor(self.player))
        self.assertContains(self.passport(), "سجّل دخولك")
        self.assertContains(self.passport(viewer=self.stranger), "PLAYER PASSPORT")

    def test_hidden_sections_stay_hidden_from_others(self):
        self.set(show_stats=False, show_history=False, show_achievements=False, show_teams=False)
        create_team(captain=self.player, name="صقور السر", city="الرياض")
        other = self.passport(viewer=self.stranger)
        for text in ("مرات MVP", "آخر المباريات", "الإنجازات", "صقور السر", "المسيرة"):
            self.assertNotContains(other, text)
        mine = self.passport(viewer=self.player)
        for text in ("مرات MVP", "آخر المباريات", "الإنجازات", "صقور السر"):
            self.assertContains(mine, text)

    def test_never_shows_contact_or_birth_date(self):
        User.objects.filter(pk=self.player.pk).update(email="ali-private@example.com")
        self.set(date_of_birth=date(1995, 3, 4))
        response = self.passport(viewer=self.stranger)
        self.assertNotContains(response, "ali-private@example.com")
        self.assertNotContains(response, self.player.phone)
        self.assertNotContains(response, "1995")

    def test_scout_needs_the_players_consent(self):
        scout = make_user("scout1", User.Role.SCOUT)
        self.assertEqual(self.passport(viewer=scout).status_code, 403)

    def test_public_profile_page_goes_through_the_passport(self):
        self.set(passport_visibility=Profile.Visibility.PRIVATE)
        self.client.force_login(self.stranger)
        response = self.client.get(reverse("accounts:public_profile", args=[self.player.username]), follow=True)
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(response, "متوسط التقييم", status_code=403)

    def test_player_saves_their_own_privacy(self):
        self.client.force_login(self.player)
        response = self.client.post(reverse("player:settings"), {
            "save_privacy": "1", "passport_visibility": "members", "show_stats": "on", "show_teams": "on",
        })
        self.assertRedirects(response, reverse("player:settings"))
        self.player.profile.refresh_from_db()
        self.assertEqual(self.player.profile.passport_visibility, "members")
        self.assertTrue(self.player.profile.show_stats)
        self.assertFalse(self.player.profile.show_history)
        self.assertFalse(self.player.profile.show_achievements)
        # The form only ever edits the signed-in player's own profile.
        self.assertEqual(self.mate.profile.passport_visibility, "public")

    def test_bad_visibility_value_is_rejected(self):
        self.client.force_login(self.player)
        self.client.post(reverse("player:settings"), {"save_privacy": "1", "passport_visibility": "everyone"})
        self.player.profile.refresh_from_db()
        self.assertEqual(self.player.profile.passport_visibility, "public")

    def test_membership_number_is_random_not_the_database_id(self):
        response = self.passport(viewer=self.player)
        card = WalletPass.objects.get(user=self.player)
        self.assertTrue(card.serial.startswith("KM-"))
        self.assertNotEqual(card.serial, str(card.pk))
        self.assertContains(response, card.serial)


# ---- Statistics ----------------------------------------------------------------------------------------------------

class OpenMatchStatsTests(MatchCase):
    def test_counts_ratings_and_mvp(self):
        self.finish()
        rate_player(self.match, rater=self.mate, rated=self.player, score=4)
        vote_mvp(self.match, voter=self.mate, nominee=self.player)
        self.finish(hours_ago=60)
        data = journey.overview(self.player)
        self.assertEqual(data["numbers"]["played"], 1)
        self.assertEqual(data["numbers"]["rating"], 4)
        self.assertEqual(data["numbers"]["mvp"], 1)
        game = data["games"][0]
        self.assertEqual((game.kind, game.rating, game.mvp, game.result), ("match", 4.0, True, ""))

    def test_untracked_numbers_are_unavailable_not_zero(self):
        self.finish()
        data = journey.overview(self.player)
        self.assertFalse(data["record"].tracked)
        cards = {c["key"]: c for c in journey.focus(self.player.profile, data["numbers"], data["record"])}
        self.assertIsNone(cards["goals"]["value"])
        self.assertEqual(cards["goals"]["note"], journey.CUP_ONLY)
        self.assertIsNone(cards["rating"]["value"])
        self.assertContains(self.passport(viewer=self.player), "تنحسب من مباريات البطولات بس")

    def test_position_picks_the_numbers(self):
        Profile.objects.filter(user=self.player).update(position=Profile.Position.GOALKEEPER)
        self.player.profile.refresh_from_db()
        data = journey.overview(self.player)
        keys = [c["key"] for c in journey.focus(self.player.profile, data["numbers"], data["record"])]
        self.assertIn("clean_sheets", keys)
        self.assertNotIn("goals", keys)


class TournamentStatsTests(FourTeamCase):
    def setUp(self):
        super().setUp()
        self.home, self.away = squad(self.semi1.home), squad(self.semi1.away)
        self.star = self.home[0]

    def test_wins_goals_assists_and_clean_sheets(self):
        cup.record_result(self.semi1, by=self.organizer, home_score=3, away_score=0, events=[
            goal("home", self.star, self.home[1]), goal("home", self.star), goal("home", self.star),
        ])
        self.final.refresh_from_db()
        cup.record_result(self.semi2, by=self.organizer, home_score=1, away_score=0)
        self.semi1.refresh_from_db()
        self.final.refresh_from_db()
        cup.record_result(self.final, by=self.organizer, home_score=1, away_score=2,
                          lineup={"home": [self.star.pk], "away": []} if self.final.home_id == self.semi1.winner_id
                          else {"away": [self.star.pk], "home": []})
        rec = journey.overview(self.star)["record"]
        self.assertEqual((rec.games, rec.won, rec.lost, rec.drawn), (2, 1, 1, 0))
        self.assertEqual((rec.goals, rec.assists, rec.hat_tricks, rec.clean_sheets), (3, 0, 1, 1))
        self.assertEqual(journey.overview(self.home[1])["record"].assists, 1)

    def test_level_score_decided_on_penalties_is_a_draw(self):
        cup.record_result(self.semi1, by=self.organizer, home_score=1, away_score=1, home_penalties=4, away_penalties=3,
                          lineup={"home": [self.star.pk], "away": []})
        game = journey.tournament_games(self.star)[0]
        self.assertEqual(game.result, "draw")
        self.assertIn("ترجيح 4 - 3", game.penalties)

    def test_linked_open_match_is_counted_once(self):
        owner = make_user("towner", User.Role.STADIUM_OWNER)
        stadium = make_stadium(owner, hours=(time(16), time(23)), price_per_hour=Decimal("100"))
        day = timezone.localdate() + timedelta(days=1)
        booking = create_booking(player=self.star, stadium=stadium, day=day, start=local(day, 20), slot_count=1)
        match = open_match(booking=booking, by=self.star, capacity=10)
        mate = self.home[1]
        join_match(match, mate)
        Fixture.objects.filter(pk=self.semi1.pk).update(match=match)
        self.semi1.refresh_from_db()
        end = timezone.now() - timedelta(hours=60)
        Match.objects.filter(pk=match.pk).update(start=end - timedelta(hours=1), end=end)
        MvpVote.objects.create(match=match, voter=mate, nominee=self.star)
        cup.record_result(self.semi1, by=self.organizer, home_score=2, away_score=0, mvp=self.star.pk,
                          events=[goal("home", self.star)])
        data = journey.overview(self.star)
        self.assertEqual(len([g for g in data["games"] if g.match_id == match.pk]), 1)
        self.assertEqual(data["numbers"]["played"], 1)
        self.assertEqual(data["numbers"]["mvp"], 1)

    def test_finishes_and_achievements(self):
        cup.record_result(self.semi1, by=self.organizer, home_score=3, away_score=0, events=[
            goal("home", self.star), goal("home", self.star), goal("home", self.star),
        ])
        cup.record_result(self.semi2, by=self.organizer, home_score=1, away_score=0)
        self.semi1.refresh_from_db()
        self.final.refresh_from_db()
        star_home = self.final.home_id == self.semi1.winner_id
        with self.captureOnCommitCallbacks(execute=True):
            cup.record_result(self.final, by=self.organizer, home_score=2 if star_home else 0, away_score=0 if star_home else 2,
                              lineup={"home" if star_home else "away": [self.star.pk]})
        keys = set(Achievement.objects.filter(user=self.star).values_list("key", flat=True))
        self.assertTrue({"first_win", "first_goal", "hat_trick", "champion", "top_scorer"} <= keys)
        loser = squad(self.final.away if star_home else self.final.home)[0]
        self.assertIn("runner_up", set(Achievement.objects.filter(user=loser).values_list("key", flat=True)))
        # Champion and runner-up are announced by the tournament itself; no second notification for the badge.
        self.assertFalse(Notification.objects.filter(user=self.star, key="achievement-champion").exists())
        self.assertTrue(Notification.objects.filter(user=self.star, key="achievement-hat_trick").exists())
        self.assertContains(self.client.get(reverse("passport", args=[self.star.username])), "بطل بطولة")

    def test_query_count_does_not_grow_with_games(self):
        cup.record_result(self.semi1, by=self.organizer, home_score=1, away_score=0, events=[goal("home", self.star)])
        with CaptureQueriesContext(connection) as one:
            journey.tournament_games(self.star)
        cup.record_result(self.semi2, by=self.organizer, home_score=1, away_score=0)
        self.semi1.refresh_from_db()
        self.final.refresh_from_db()
        side = "home" if self.final.home_id == self.semi1.winner_id else "away"
        cup.record_result(self.final, by=self.organizer, home_score=1 if side == "home" else 0,
                          away_score=0 if side == "home" else 1, events=[goal(side, self.star)])
        with CaptureQueriesContext(connection) as two:
            games = journey.tournament_games(self.star)
        self.assertEqual(len(games), 2)
        self.assertEqual(len(one), len(two))


# ---- Achievements --------------------------------------------------------------------------------------------------

class AchievementTests(MatchCase):
    def test_first_match_with_the_date_it_happened_and_one_notification(self):
        self.finish()
        new = achievements.sync(self.mate)
        self.assertEqual([a.key for a in new], ["first_match"])
        self.assertEqual(new[0].earned_at, self.match.start)
        with self.captureOnCommitCallbacks(execute=True):
            pass
        self.assertEqual(achievements.sync(self.mate), [])
        self.assertEqual(Achievement.objects.filter(user=self.mate, key="first_match").count(), 1)

    def test_notification_once_and_after_commit(self):
        self.finish()
        with self.captureOnCommitCallbacks(execute=True):
            achievements.sync(self.mate)
            self.assertFalse(Notification.objects.filter(user=self.mate, kind="achievement").exists())
        note = Notification.objects.get(user=self.mate, kind="achievement")
        self.assertEqual(note.title, "إنجاز جديد يا بطل! 🏆")
        self.assertIn("أول مباراة", note.body)
        with self.captureOnCommitCallbacks(execute=True):
            achievements.sync(self.mate)
        self.assertEqual(Notification.objects.filter(user=self.mate, kind="achievement").count(), 1)

    def test_old_achievements_are_recorded_quietly(self):
        self.finish(hours_ago=24 * 40)
        with self.captureOnCommitCallbacks(execute=True):
            achievements.sync(self.mate)
        self.assertTrue(Achievement.objects.filter(user=self.mate, key="first_match").exists())
        self.assertFalse(Notification.objects.filter(user=self.mate, kind="achievement").exists())

    def test_preferences_are_respected(self):
        NotificationPreference.objects.create(user=self.mate, channels={"performance": {"on": False}})
        self.finish()
        with self.captureOnCommitCallbacks(execute=True):
            achievements.sync(self.mate)
        self.assertTrue(Achievement.objects.filter(user=self.mate, key="first_match").exists())
        self.assertFalse(Notification.objects.filter(user=self.mate, kind="achievement").exists())

    def test_notification_failure_never_undoes_the_award(self):
        self.finish()
        with mock.patch("notifications.services.notify", side_effect=RuntimeError("push down")):
            with self.captureOnCommitCallbacks(execute=True):
                new = achievements.sync(self.mate)
        self.assertEqual([a.key for a in new], ["first_match"])
        self.assertTrue(Achievement.objects.filter(user=self.mate, key="first_match").exists())

    def test_absent_player_earns_nothing(self):
        self.finish()
        Participant.objects.filter(match=self.match, player=self.mate).update(no_show=True)
        self.assertEqual(achievements.sync(self.mate), [])

    def test_team_and_captain(self):
        create_team(captain=self.player, name="صقور", city="الرياض")
        keys = {a.key for a in achievements.sync(self.player)}
        self.assertTrue({"team_player", "captain"} <= keys)

    def test_mvp_result_awards_the_badge(self):
        self.finish()
        vote_mvp(self.match, voter=self.player, nominee=self.mate)
        self.finish(hours_ago=60)
        from matches.services import announce_mvp

        announce_mvp(self.match)
        self.assertTrue(Achievement.objects.filter(user=self.mate, key="first_mvp").exists())

    def test_hidden_achievements_and_others_see_only_earned(self):
        self.finish()
        achievements.sync(self.mate)
        response = self.passport(user=self.mate, viewer=self.stranger)
        self.assertContains(response, "أول مباراة")
        self.assertNotContains(response, "نص المية")  # not earned: only the player sees what's left
        Profile.objects.filter(user=self.mate).update(show_achievements=False)
        self.assertNotContains(self.passport(user=self.mate, viewer=self.stranger), "أول مباراة")

    def test_stadium_owners_and_scouts_get_none(self):
        self.assertEqual(achievements.sync(self.owner), [])
        self.assertEqual(achievements.sync(make_user("sc", User.Role.SCOUT)), [])

    def test_scheduled_sync_reaches_players_of_recent_games(self):
        self.finish()
        self.assertGreaterEqual(achievements.sync_recent(), 1)
        self.assertTrue(Achievement.objects.filter(user=self.mate, key="first_match").exists())

    def test_every_rule_has_a_unique_key_and_text(self):
        keys = [r.key for r in achievements.RULES_LIST]
        self.assertEqual(len(keys), len(set(keys)))
        for rule in achievements.RULES_LIST:
            self.assertTrue(rule.name and rule.how and rule.icon)


# ---- Match history ---------------------------------------------------------------------------------------------------

class MatchHistoryTests(MatchCase):
    def tab(self, show, user=None):
        self.client.force_login(user or self.mate)
        return self.client.get(reverse("player:matches"), {"show": show})

    def test_upcoming_completed_and_cancelled(self):
        self.assertContains(self.tab("upcoming"), self.match.display_title)
        self.assertNotContains(self.tab("completed"), self.match.display_title)
        self.finish()
        self.assertContains(self.tab("completed"), self.match.display_title)
        self.assertContains(self.tab("completed"), "ما تُسجَّل لها نتيجة")

    def test_cancelled_match(self):
        cancel_match(self.match, reason="المطر")
        response = self.tab("cancelled")
        self.assertContains(response, self.match.display_title)
        self.assertContains(response, "المطر")
        self.assertNotContains(self.tab("upcoming"), self.match.display_title)

    def test_waiting_list_position(self):
        Match.objects.filter(pk=self.match.pk).update(capacity=4)
        for i in range(2):
            join_match(self.match, make_user(f"x{i}"))
        late = make_user("late")
        join_match(self.match, late)
        self.assertContains(self.tab("upcoming", late), "قائمة الانتظار #1")

    def test_only_their_own_matches(self):
        self.assertNotContains(self.tab("upcoming", self.stranger), self.match.display_title)

    def test_login_required_and_owners_sent_away(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("player:matches")).status_code, 302)
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse("player:matches")), reverse("owner:overview"))

    def test_unknown_tab_falls_back(self):
        self.assertEqual(self.tab("../../etc").status_code, 200)


class TournamentHistoryTests(FourTeamCase):
    def test_team_fixture_shows_upcoming_then_completed(self):
        member = squad(self.semi1.home)[1]
        Fixture.objects.filter(pk=self.semi1.pk).update(scheduled_at=timezone.now() + timedelta(days=2))
        rows = journey.upcoming_rows(member)
        self.assertTrue(any(r["kind"] == "tournament" for r in rows))
        cup.record_result(self.semi1, by=self.organizer, home_score=2, away_score=1, lineup={"home": [member.pk]})
        self.assertFalse(any(r["kind"] == "tournament" and r["url"] == self.semi1.get_absolute_url()
                             for r in journey.upcoming_rows(member)))
        self.assertEqual(journey.completed_games(member)[0].result, "win")


# ---- Dashboards --------------------------------------------------------------------------------------------------------

class DashboardTests(MatchCase):
    def home(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("player:home"))

    def test_match_organizer_sees_their_matches(self):
        response = self.home(self.player)
        self.assertContains(response, "مباريات تنظّمها")
        self.assertContains(response, reverse("matches:balance", args=[self.match.pk]))
        self.assertNotContains(self.home(self.mate), "مباريات تنظّمها")

    def test_captain_sees_their_team(self):
        team = create_team(captain=self.mate, name="نجوم", city="الرياض")
        response = self.home(self.mate)
        self.assertContains(response, reverse("teams:dashboard", args=[team.pk]))
        self.assertNotContains(self.home(self.stranger), reverse("teams:dashboard", args=[team.pk]))

    def test_recent_results_achievements_and_notifications(self):
        self.finish()
        response = self.home(self.mate)
        self.assertContains(response, "آخر نتائجك")
        self.assertContains(response, self.match.display_title)
        self.assertContains(response, "أول مباراة")  # synced on the way in
        self.assertContains(response, "آخر الإشعارات")

    def test_other_roles_keep_their_own_dashboards(self):
        organizer = make_user("org9", User.Role.ORGANIZER)
        self.assertNotContains(self.home(organizer), "آخر نتائجك")
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse("player:home")), reverse("owner:overview"))
        self.assertEqual(achievements.sync(organizer), [])


class BookingPrivacyTests(MatchCase):
    def test_achievement_from_a_booking_never_links_to_it(self):
        from bookings.models import Booking

        day = timezone.localdate() - timedelta(days=3)
        Booking.objects.filter(pk=self.match.booking_id).update(start=local(day, 20), end=local(day, 21))
        Match.objects.filter(pk=self.match.pk).update(status=Match.Status.CANCELLED)
        achievements.sync(self.player)
        first = Achievement.objects.get(user=self.player, key="first_match")
        self.assertEqual(first.url, "")
        booking = Booking.objects.get(pk=self.match.booking_id)
        self.assertNotContains(self.passport(viewer=self.stranger), booking.reference)
