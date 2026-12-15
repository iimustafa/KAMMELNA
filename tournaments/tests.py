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


class TournamentTests(TestCase):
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
