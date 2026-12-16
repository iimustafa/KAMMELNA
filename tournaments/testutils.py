"""Shared setup for the tournament and team tests."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from stadiums.tests import make_user
from teams.models import Membership
from teams.services import create_team

from . import services
from .models import Fixture, Tournament


def make_team(name, size=3, captain=None, **extra):
    captain = captain or make_user(f"cap-{name}")
    team = create_team(captain=captain, name=name, city="الرياض", **extra)
    for i in range(size - 1):
        Membership.objects.create(team=team, player=make_user(f"{name}-p{i}"))
    return team


class CupCase(TestCase):
    """An organizer, an open tournament and helpers to fill and play it."""

    max_teams = 8

    def setUp(self):
        self.organizer = make_user("org", User.Role.ORGANIZER)
        today = timezone.localdate()
        self.t = Tournament.objects.create(
            name="كأس الاختبار", organizer=self.organizer, city="الرياض", starts_on=today + timedelta(days=10),
            registration_closes=today + timedelta(days=5), max_teams=self.max_teams, min_players=3,
        )

    def open(self):
        services.open_registration(self.t, by=self.organizer)
        self.t.refresh_from_db()

    def enter(self, count, size=3):
        if self.t.status == Tournament.Status.DRAFT:
            self.open()
        teams = [make_team(f"team{i}", size=size) for i in range(count)]
        entries = [services.register(self.t, team, by=team.captain) for team in teams]
        return teams, entries

    def draw(self, seed=7):
        services.start(self.t, by=self.organizer, seed=seed)
        self.t.refresh_from_db()

    def round(self, number):
        return list(Fixture.objects.filter(tournament=self.t, round=number).order_by("slot"))

    def play_round(self, number, home=2, away=1):
        for fixture in self.round(number):
            if fixture.ready:
                services.record_result(fixture, by=self.organizer, home_score=home, away_score=away)
