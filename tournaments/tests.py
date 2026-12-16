from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from stadiums.tests import make_user
from teams.models import Membership
from teams.services import create_team

from .models import Fixture, Tournament
from .services import TournamentError, open_registration, record_result, register, start, withdraw
from .stats import tournament_stats


class TournamentSetup(TestCase):
    def setUp(self):
        self.organizer = make_user("org", User.Role.ORGANIZER)
        today = timezone.localdate()
        self.tournament = Tournament.objects.create(
            name="كأس الاختبار", organizer=self.organizer, city="الرياض", starts_on=today + timedelta(days=10),
            registration_closes=today + timedelta(days=5), max_teams=8, min_players=3,
        )
        self.teams = []
        for i in range(5):
            captain = make_user(f"cap{i}")
            team = create_team(captain=captain, name=f"فريق {i}", city="الرياض")
            for j in range(2):
                Membership.objects.create(team=team, player=make_user(f"m{i}{j}"))
            self.teams.append(team)

    def enter(self, count):
        open_registration(self.tournament, by=self.organizer)
        for team in self.teams[:count]:
            register(self.tournament, team, by=team.captain)


class TournamentTests(TournamentSetup):
    def test_registration_rules(self):
        team = self.teams[0]
        with self.assertRaises(TournamentError):  # still a draft
            register(self.tournament, team, by=team.captain)
        with self.assertRaises(TournamentError):  # only the organizer opens it
            open_registration(self.tournament, by=team.captain)
        open_registration(self.tournament, by=self.organizer)
        with self.assertRaises(TournamentError):  # only the captain registers
            register(self.tournament, team, by=team.memberships.exclude(player=team.captain).first().player)
        register(self.tournament, team, by=team.captain)
        with self.assertRaises(TournamentError):
            register(self.tournament, team, by=team.captain)
        withdraw(self.tournament, team, by=team.captain)
        self.assertEqual(self.tournament.entries.count(), 0)

    def test_small_team_rejected(self):
        open_registration(self.tournament, by=self.organizer)
        small = create_team(captain=make_user("solo"), name="وحيد", city="الرياض")
        with self.assertRaisesMessage(TournamentError, "3"):
            register(self.tournament, small, by=small.captain)

    def test_five_teams_make_an_eight_bracket_with_byes(self):
        self.enter(5)
        start(self.tournament, by=self.organizer, seed=1)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.bracket_size, 8)
        self.assertEqual(self.tournament.rounds, 3)
        first = Fixture.objects.filter(tournament=self.tournament, round=1)
        self.assertEqual(first.count(), 4)
        self.assertEqual(first.filter(is_bye=True).count(), 3)
        # Bye winners already sit in round two.
        second = Fixture.objects.filter(tournament=self.tournament, round=2)
        filled = sum(bool(f.home_id) + bool(f.away_id) for f in second)
        self.assertEqual(filled, 3)

    def test_play_to_champion(self):
        self.enter(4)
        start(self.tournament, by=self.organizer, seed=3)
        for fixture in Fixture.objects.filter(tournament=self.tournament, round=1):
            record_result(fixture, by=self.organizer, home_score=2, away_score=1)
        final = Fixture.objects.get(tournament=self.tournament, round=2)
        self.assertTrue(final.ready)
        with self.assertRaises(TournamentError):  # a draw needs a penalties winner
            record_result(final, by=self.organizer, home_score=1, away_score=1)
        record_result(final, by=self.organizer, home_score=1, away_score=1, penalties_winner="away")
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.status, Tournament.Status.FINISHED)
        self.assertEqual(self.tournament.champion, final.away)

    def test_only_organizer_records(self):
        self.enter(2)
        start(self.tournament, by=self.organizer)
        fixture = Fixture.objects.get(tournament=self.tournament, round=1)
        with self.assertRaises(TournamentError):
            record_result(fixture, by=self.teams[0].captain, home_score=1, away_score=0)

    def test_pages(self):
        self.enter(4)
        start(self.tournament, by=self.organizer, seed=2)
        self.assertContains(self.client.get(reverse("tournaments:list") + "?show=ongoing"), "كأس الاختبار")
        self.assertContains(self.client.get(self.tournament.get_absolute_url()), "نصف النهائي")


class TournamentStatsTests(TournamentSetup):
    def play_four(self):
        self.enter(4)
        start(self.tournament, by=self.organizer, seed=5)
        semi1, semi2 = Fixture.objects.filter(tournament=self.tournament, round=1).order_by("slot")
        record_result(semi1, by=self.organizer, home_score=4, away_score=0)
        record_result(semi2, by=self.organizer, home_score=1, away_score=1, penalties_winner="away")
        final = Fixture.objects.get(tournament=self.tournament, round=2)
        record_result(final, by=self.organizer, home_score=2, away_score=3)
        self.tournament.refresh_from_db()
        return semi1, semi2, final

    def test_totals_and_records(self):
        semi1, semi2, final = self.play_four()
        stats = tournament_stats(self.tournament)
        self.assertEqual((stats.played, stats.goals, stats.shootouts, stats.average), (3, 11, 1, 3.7))
        self.assertEqual(stats.biggest_win.pk, semi1.pk)
        self.assertEqual(stats.highest_scoring.pk, final.pk)

    def test_table_order_and_lines(self):
        semi1, semi2, final = self.play_four()
        stats = tournament_stats(self.tournament)
        champion = stats.table[0]
        self.assertTrue(champion.is_champion)
        self.assertEqual(champion.entry.pk, self.tournament.champion_id)
        self.assertEqual(champion.stage, "البطل")
        self.assertEqual((champion.played, champion.won, champion.lost), (2, 2, 0))
        runner_up = stats.table[1]
        self.assertEqual((runner_up.stage, runner_up.won, runner_up.lost), ("النهائي", 1, 1))
        self.assertEqual([l.stage for l in stats.table[2:]], ["نصف النهائي", "نصف النهائي"])
        self.assertEqual(sum(l.scored for l in stats.table), 11)
        self.assertEqual(sum(l.difference for l in stats.table), 0)
        self.assertEqual([l.entry.pk for l in stats.best_attack], [semi1.winner_id])

    def test_byes_are_not_counted_as_games(self):
        self.enter(5)
        start(self.tournament, by=self.organizer, seed=1)
        stats = tournament_stats(self.tournament)
        self.assertEqual(stats.played, 0)
        self.assertEqual(len(stats.table), 5)
        self.assertTrue(all(l.played == 0 for l in stats.table))

    def test_page_shows_stats_only_after_draw(self):
        self.enter(4)
        url = reverse("tournaments:detail", args=[self.tournament.pk])
        self.assertNotContains(self.client.get(url), "إحصائيات البطولة")
        start(self.tournament, by=self.organizer, seed=5)
        response = self.client.get(url)
        self.assertContains(response, "إحصائيات البطولة")
        self.assertContains(response, "ترتيب الفرق")
