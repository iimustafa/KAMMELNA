"""Phase 5: fixtures, results, progression, and statistics from real records."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification
from stadiums.tests import make_user

from . import services, stats
from .models import Appearance, Fixture, FixtureEvent, Tournament
from .services import TournamentError
from .testutils import CupCase


def squad(entry):
    return [m.player for m in entry.team.memberships.select_related("player").order_by("pk")]


class FourTeamCase(CupCase):
    def setUp(self):
        super().setUp()
        self.teams, self.entries = self.enter(4)
        self.draw(seed=3)
        self.semi1, self.semi2 = self.round(1)
        self.final = self.round(2)[0]


class ResultRuleTests(FourTeamCase):
    def test_fixtures_created_for_every_round(self):
        self.assertEqual([f.round for f in Fixture.objects.filter(tournament=self.t)], [1, 1, 2])
        self.assertFalse(self.final.ready)

    def test_score_validation(self):
        for home, away in ((-1, 0), (100, 0), ("x", 1), (None, 1)):
            with self.assertRaises(TournamentError):
                services.save_result(self.semi1, by=self.organizer, home_score=home, away_score=away)

    def test_penalties(self):
        with self.assertRaisesMessage(TournamentError, "الترجيح"):
            services.record_result(self.semi1, by=self.organizer, home_score=1, away_score=1)
        with self.assertRaisesMessage(TournamentError, "تعادل"):
            services.record_result(self.semi1, by=self.organizer, home_score=2, away_score=1, home_penalties=4, away_penalties=3)
        with self.assertRaisesMessage(TournamentError, "ما ينتهي بتعادل"):
            services.record_result(self.semi1, by=self.organizer, home_score=1, away_score=1, home_penalties=3, away_penalties=3)
        fixture = services.record_result(self.semi1, by=self.organizer, home_score=1, away_score=1, home_penalties=2, away_penalties=4)
        self.assertEqual(fixture.winner_id, self.semi1.away_id)
        self.assertEqual((fixture.home_score, fixture.away_score, fixture.home_penalties), (1, 1, 2))
        self.assertTrue(fixture.went_to_penalties)

    def test_draft_does_not_advance_until_confirmed(self):
        services.save_result(self.semi1, by=self.organizer, home_score=3, away_score=0)
        self.final.refresh_from_db()
        self.assertIsNone(self.final.home_id)
        self.semi1.refresh_from_db()
        self.assertTrue(self.semi1.has_draft_result)
        services.confirm_result(self.semi1, by=self.organizer)
        self.final.refresh_from_db()
        self.assertEqual(self.final.home_id, self.semi1.home_id)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tournament.Status.ONGOING)
        with self.assertRaises(TournamentError):  # can't confirm twice
            services.confirm_result(self.semi1, by=self.organizer)

    def test_only_organizer(self):
        player = self.teams[0].captain
        with self.assertRaises(TournamentError):
            services.record_result(self.semi1, by=player, home_score=1, away_score=0)
        self.client.force_login(player)
        response = self.client.post(reverse("tournaments:fixture_action", args=[self.t.pk, self.semi1.pk, "result"]),
                                    {"home_score": 1, "away_score": 0, "confirm": "1"})
        self.assertEqual(response.status_code, 403)
        self.semi1.refresh_from_db()
        self.assertIsNone(self.semi1.winner_id)

    def test_fixture_of_another_tournament(self):
        other = Tournament.objects.create(name="ثانية", organizer=self.organizer, city="الرياض", starts_on=self.t.starts_on,
                                          registration_closes=self.t.registration_closes)
        self.client.force_login(self.organizer)
        response = self.client.post(reverse("tournaments:fixture_action", args=[other.pk, self.semi1.pk, "result"]),
                                    {"home_score": 1, "away_score": 0})
        self.assertEqual(response.status_code, 404)

    def test_final_crowns_champion_and_notifies(self):
        self.play_round(1)
        self.final.refresh_from_db()
        with self.captureOnCommitCallbacks(execute=True):
            services.record_result(self.final, by=self.organizer, home_score=0, away_score=2)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tournament.Status.FINISHED)
        self.assertEqual(self.t.champion_id, self.final.away_id)
        champion_captain = self.final.away.team.captain
        runner_captain = self.final.home.team.captain
        self.assertTrue(Notification.objects.filter(user=champion_captain, event="tournament.champion").exists())
        self.assertTrue(Notification.objects.filter(user=runner_captain, event="tournament.runner_up").exists())
        loser_of_semi = self.semi1.away.team.captain
        self.assertTrue(Notification.objects.filter(user=loser_of_semi, event="tournament.finished").exists())
        self.assertFalse(Notification.objects.filter(user=champion_captain, event="tournament.finished").exists())

    def test_qualified_and_eliminated_notifications(self):
        with self.captureOnCommitCallbacks(execute=True):
            services.record_result(self.semi1, by=self.organizer, home_score=2, away_score=0)
        self.assertTrue(Notification.objects.filter(user=self.semi1.home.team.captain, event="tournament.qualified").exists())
        self.assertTrue(Notification.objects.filter(user=self.semi1.away.team.captain, event="tournament.eliminated").exists())
        self.assertFalse(Notification.objects.filter(user=self.semi2.home.team.captain, event="tournament.qualified").exists())


class FixtureStateTests(FourTeamCase):
    def test_schedule_and_change_notifies(self):
        when = timezone.now() + timedelta(days=3)
        with self.captureOnCommitCallbacks(execute=True):
            services.schedule(self.semi1, by=self.organizer, when=when)
            services.schedule(self.semi1, by=self.organizer, when=when + timedelta(hours=2))
        captain = self.semi1.home.team.captain
        titles = list(Notification.objects.filter(user=captain, event="tournament.schedule").values_list("title", flat=True))
        self.assertIn("تحدد موعد مباراتكم 📅", titles)
        self.assertIn("تغيّر موعد مباراتكم 📅", titles)
        with self.assertRaises(TournamentError):
            services.schedule(self.semi1, by=captain, when=when)

    def test_postponed_and_cancelled(self):
        services.set_fixture_status(self.semi1, by=self.organizer, status=Fixture.Status.POSTPONED, note="مطر")
        with self.assertRaisesMessage(TournamentError, "مؤجلة"):
            services.record_result(self.semi1, by=self.organizer, home_score=1, away_score=0)
        services.schedule(self.semi1, by=self.organizer, when=timezone.now() + timedelta(days=1))
        self.semi1.refresh_from_db()
        self.assertEqual(self.semi1.status, Fixture.Status.SCHEDULED)
        services.set_fixture_status(self.semi1, by=self.organizer, status=Fixture.Status.CANCELLED)
        with self.assertRaises(TournamentError):
            services.record_result(self.semi1, by=self.organizer, home_score=1, away_score=0)
        with self.assertRaisesMessage(TournamentError, "سبب"):
            services.award_walkover(self.semi1, by=self.organizer, side="away", note="")
        services.award_walkover(self.semi1, by=self.organizer, side="away", note="الفريق الأول ما حضر")
        self.final.refresh_from_db()
        self.assertEqual(self.final.home_id, self.semi1.away_id)

    def test_abandoned_clears_score_and_can_be_replayed(self):
        services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0)
        services.set_fixture_status(self.semi1, by=self.organizer, status=Fixture.Status.ABANDONED)
        self.semi1.refresh_from_db()
        self.assertIsNone(self.semi1.home_score)
        self.assertIsNone(self.semi1.winner_id)
        services.record_result(self.semi1, by=self.organizer, home_score=0, away_score=1)
        self.semi1.refresh_from_db()
        self.assertEqual(self.semi1.status, Fixture.Status.COMPLETED)

    def test_reopen_to_correct(self):
        services.record_result(self.semi1, by=self.organizer, home_score=2, away_score=0)
        services.reopen_result(self.semi1, by=self.organizer)
        self.final.refresh_from_db()
        self.assertIsNone(self.final.home_id)
        services.record_result(self.semi1, by=self.organizer, home_score=0, away_score=2)
        self.final.refresh_from_db()
        self.assertEqual(self.final.home_id, self.semi1.away_id)
        services.record_result(self.semi2, by=self.organizer, home_score=1, away_score=0)
        self.final.refresh_from_db()
        services.save_result(self.final, by=self.organizer, home_score=1, away_score=0)
        with self.assertRaisesMessage(TournamentError, "افتحها أول"):
            services.reopen_result(self.semi1, by=self.organizer)

    def test_reopen_final_uncrowns(self):
        self.play_round(1)
        self.final.refresh_from_db()
        services.record_result(self.final, by=self.organizer, home_score=1, away_score=0)
        services.reopen_result(self.final, by=self.organizer)
        self.t.refresh_from_db()
        self.assertIsNone(self.t.champion_id)
        self.assertEqual(self.t.status, Tournament.Status.ONGOING)

    def test_reminder_sent_once(self):
        Fixture.objects.filter(pk=self.semi1.pk).update(scheduled_at=timezone.now() + timedelta(hours=2))
        first = services.run_scheduled()
        second = services.run_scheduled()
        self.assertGreater(first["reminded"], 0)
        self.assertEqual(second["reminded"], 0)


class EventTests(FourTeamCase):
    def setUp(self):
        super().setUp()
        self.home, self.away = squad(self.semi1.home), squad(self.semi1.away)

    def goal(self, side, player, assist=None, kind="goal"):
        return {"kind": kind, "side": side, "player": player.pk, "assist": assist.pk if assist else None, "minute": 10}

    def test_scorer_must_be_in_that_squad(self):
        with self.assertRaisesMessage(TournamentError, "مو من الفريق"):
            services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0, events=[self.goal("home", self.away[0])])

    def test_goals_cannot_exceed_the_score(self):
        with self.assertRaisesMessage(TournamentError, "أكثر من نتيجة"):
            services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0,
                                 events=[self.goal("home", self.home[0]), self.goal("home", self.home[1])])
        with self.assertRaisesMessage(TournamentError, "أكثر من نتيجة"):  # an own goal counts for the other side
            services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0, events=[self.goal("home", self.home[0], kind="own_goal")])

    def test_assist_from_a_teammate(self):
        with self.assertRaisesMessage(TournamentError, "زميل"):
            services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0, events=[self.goal("home", self.home[0], self.away[0])])
        with self.assertRaises(TournamentError):
            services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0, events=[self.goal("home", self.home[0], self.home[0])])

    def test_resaving_replaces_events_without_double_counting(self):
        events = [self.goal("home", self.home[0], self.home[1])]
        services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0, events=events)
        services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0, events=events, confirm=True)
        self.assertEqual(FixtureEvent.objects.filter(fixture=self.semi1).count(), 1)
        row = next(p for p in stats.player_table(self.t) if p["player_id"] == self.home[0].pk)
        self.assertEqual((row["goals"], row["played"]), (1, 1))

    def test_scorers_are_added_to_the_lineup(self):
        services.record_result(self.semi1, by=self.organizer, home_score=1, away_score=0,
                               events=[self.goal("home", self.home[0], self.home[1])], lineup={"home": [self.home[2].pk], "away": []})
        self.assertEqual(set(Appearance.objects.filter(fixture=self.semi1).values_list("player_id", flat=True)),
                         {self.home[0].pk, self.home[1].pk, self.home[2].pk})

    def test_mvp_must_have_played(self):
        with self.assertRaisesMessage(TournamentError, "أفضل لاعب"):
            services.save_result(self.semi1, by=self.organizer, home_score=1, away_score=0, mvp=self.home[0].pk)

    def test_view_parses_the_form(self):
        self.client.force_login(self.organizer)
        response = self.client.post(reverse("tournaments:fixture_action", args=[self.t.pk, self.semi1.pk, "result"]), {
            "home_score": 2, "away_score": 1, "event_count": 3,
            "event-0-kind": "goal", "event-0-player": f"home:{self.home[0].pk}", "event-0-assist": f"home:{self.home[1].pk}", "event-0-minute": "12",
            "event-1-kind": "goal", "event-1-player": f"away:{self.away[0].pk}",
            "event-2-kind": "yellow", "event-2-player": f"home:{self.home[2].pk}",
            "home_players": [str(p.pk) for p in self.home], "away_players": [str(p.pk) for p in self.away],
            "mvp": f"home:{self.home[0].pk}", "confirm": "1",
        })
        self.assertRedirects(response, self.semi1.get_absolute_url())
        self.semi1.refresh_from_db()
        self.assertEqual((self.semi1.status, self.semi1.mvp_id), (Fixture.Status.COMPLETED, self.home[0].pk))
        self.assertEqual(Appearance.objects.filter(fixture=self.semi1).count(), 6)
        self.assertContains(self.client.get(self.semi1.get_absolute_url()), "أحداث المباراة")


class StatisticsTests(FourTeamCase):
    def setUp(self):
        super().setUp()
        self.h1, self.a1 = squad(self.semi1.home), squad(self.semi1.away)
        self.h2, self.a2 = squad(self.semi2.home), squad(self.semi2.away)
        services.record_result(self.semi1, by=self.organizer, home_score=3, away_score=1, mvp=self.h1[0].pk, events=[
            {"kind": "goal", "side": "home", "player": self.h1[0].pk, "assist": self.h1[1].pk},
            {"kind": "goal", "side": "home", "player": self.h1[0].pk, "assist": None},
            {"kind": "own_goal", "side": "away", "player": self.a1[0].pk},
            {"kind": "goal", "side": "away", "player": self.a1[1].pk, "assist": None},
            {"kind": "yellow", "side": "away", "player": self.a1[2].pk},
        ])
        services.record_result(self.semi2, by=self.organizer, home_score=1, away_score=1, home_penalties=5, away_penalties=4, events=[
            {"kind": "goal", "side": "home", "player": self.h2[0].pk, "assist": self.h2[1].pk},
            {"kind": "goal", "side": "away", "player": self.a2[0].pk},
            {"kind": "red", "side": "away", "player": self.a2[1].pk},
        ])

    def table(self):
        return {r["entry"].pk: r for r in stats.team_table(self.t)}

    def test_team_statistics(self):
        rows = self.table()
        winner = rows[self.semi1.home_id]
        self.assertEqual((winner["played"], winner["won"], winner["lost"], winner["gf"], winner["ga"], winner["gd"]), (1, 1, 0, 3, 1, 2))
        self.assertEqual(winner["status"], "in")
        loser = rows[self.semi1.away_id]
        self.assertEqual((loser["lost"], loser["status"]), (1, "out"))
        self.assertIn("نصف النهائي", loser["stage"])
        pens = rows[self.semi2.home_id]
        self.assertEqual((pens["won"], pens["penalties"], pens["gf"], pens["ga"]), (1, 1, 1, 1))

    def test_player_statistics_and_own_goals(self):
        players = {p["player_id"]: p for p in stats.player_table(self.t)}
        self.assertEqual(players[self.h1[0].pk]["goals"], 2)
        self.assertEqual(players[self.h1[0].pk]["mvp"], 1)
        self.assertEqual(players[self.h1[1].pk]["assists"], 1)
        self.assertEqual(players[self.a1[0].pk]["goals"], 0)  # own goal: no credit
        self.assertEqual(players[self.a1[2].pk]["yellow"], 1)
        self.assertEqual(players[self.a2[1].pk]["red"], 1)
        self.assertNotIn(self.h1[2].pk, players)  # never recorded as playing

    def test_leaderboards_and_ties(self):
        boards = stats.leaderboards(self.t)
        self.assertEqual(boards["scorers"][0]["player_id"], self.h1[0].pk)
        self.assertEqual([p["rank"] for p in boards["scorers"]], [1, 2, 2, 2])
        self.assertEqual([p["rank"] for p in boards["assists"]], [1, 1])
        self.assertEqual(boards["mvp"][0]["player_id"], self.h1[0].pk)
        self.assertEqual(boards["cards"][0]["player_id"], self.a2[1].pk)

    def test_unconfirmed_results_do_not_count(self):
        self.final.refresh_from_db()
        services.save_result(self.final, by=self.organizer, home_score=4, away_score=0, events=[
            {"kind": "goal", "side": "home", "player": self.h1[0].pk}])
        players = {p["player_id"]: p for p in stats.player_table(self.t)}
        self.assertEqual(players[self.h1[0].pk]["goals"], 2)

    def test_ratings_from_the_linked_match(self):
        from bookings.services import create_booking
        from matches.models import PlayerRating
        from matches.services import open_match
        from stadiums.tests import local, make_stadium

        self.final.refresh_from_db()
        captain = self.final.home.team.captain
        stadium = make_stadium(make_user("owner", "stadium_owner"))
        day = timezone.localdate() + timedelta(days=2)
        booking = create_booking(player=captain, stadium=stadium, day=day, start=local(day, 20), slot_count=1)
        match = open_match(booking=booking, by=captain, capacity=10)
        services.link_match(self.final, by=self.organizer, match=match)
        home, away = squad(self.final.home), squad(self.final.away)
        services.record_result(self.final, by=self.organizer, home_score=1, away_score=0,
                               lineup={"home": [p.pk for p in home], "away": [p.pk for p in away]})
        target = home[1]
        PlayerRating.objects.create(match=match, rater=home[0], rated=target, score=5)
        PlayerRating.objects.create(match=match, rater=away[0], rated=target, score=4)
        PlayerRating.objects.create(match=match, rater=home[0], rated=home[2], score=5)  # one rating: below the minimum
        outsider = make_user("outsider")
        PlayerRating.objects.create(match=match, rater=home[0], rated=outsider, score=5)  # didn't play: ignored
        rated = stats.leaderboards(self.t)["rated"]
        self.assertEqual([(p["player_id"], p["rating"], p["ratings"]) for p in rated], [(target.pk, 4.5, 2)])

    def test_link_match_rules(self):
        from bookings.services import create_booking
        from matches.services import open_match
        from stadiums.tests import local, make_stadium

        self.final.refresh_from_db()
        stadium = make_stadium(make_user("owner", "stadium_owner"))
        day = timezone.localdate() + timedelta(days=2)
        stranger = make_user("stranger")
        match = open_match(booking=create_booking(player=stranger, stadium=stadium, day=day, start=local(day, 20), slot_count=1),
                           by=stranger, capacity=10)
        with self.assertRaisesMessage(TournamentError, "تنظيمك"):
            services.link_match(self.final, by=self.organizer, match=match)

    def test_one_team_per_player_in_appearances(self):
        self.final.refresh_from_db()
        shared = self.h1[2]
        self.final.away.team.memberships.create(player=shared)
        Appearance.objects.create(fixture=self.semi1, entry=self.semi1.home, player=shared)
        with self.assertRaisesMessage(TournamentError, "فريق ثاني"):
            services.save_result(self.final, by=self.organizer, home_score=1, away_score=0, lineup={"home": [], "away": [shared.pk]})

    def test_pages(self):
        for name in ("detail", "bracket", "fixtures", "results", "stats"):
            url = reverse(f"tournaments:{name}", args=[self.t.pk])
            self.assertEqual(self.client.get(url).status_code, 200, name)
        self.assertContains(self.client.get(reverse("tournaments:stats", args=[self.t.pk])), self.h1[0].get_full_name() or self.h1[0].username)
        self.client.force_login(self.organizer)
        self.assertContains(self.client.get(reverse("tournaments:manage", args=[self.t.pk])), "مباريات تحتاج شغلك")
        self.final.refresh_from_db()
        self.assertContains(self.client.get(self.final.get_absolute_url()), "احفظ واعتمد النتيجة")
