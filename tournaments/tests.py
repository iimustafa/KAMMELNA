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
        self.assertEqual(self.tournament.active_entries().count(), 0)
        self.assertEqual(self.tournament.entries.get().status, "withdrawn")  # kept as history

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
        record_result(final, by=self.organizer, home_score=1, away_score=1, home_penalties=3, away_penalties=4)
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


class RulesTests(TestCase):
    def test_parse_sections_and_items(self):
        from .rules import parse_rules

        sections = parse_rules("المباراة:\n- شوطين\n- التبديل مفتوح\n\nعامة:\n• الروح الرياضية\nسطر بدون عنوان")
        self.assertEqual([s["title"] for s in sections], ["المباراة", "عامة"])
        self.assertEqual(sections[0]["items"], ["شوطين", "التبديل مفتوح"])
        self.assertEqual(sections[1]["items"], ["الروح الرياضية", "سطر بدون عنوان"])
        self.assertEqual(parse_rules("شرط واحد")[0], {"title": "", "items": ["شرط واحد"]})
        self.assertEqual(parse_rules(""), [])

    def test_default_rules_prefilled_for_new_tournaments_only(self):
        from .forms import TournamentForm
        from .rules import DEFAULT_RULES, parse_rules

        self.assertEqual(TournamentForm().fields["rules"].initial, DEFAULT_RULES)
        self.assertEqual(len(parse_rules(DEFAULT_RULES)), 4)
        organizer = make_user("org2", User.Role.ORGANIZER)
        today = timezone.localdate()
        t = Tournament.objects.create(name="ب", organizer=organizer, city="الرياض", starts_on=today,
                                      registration_closes=today, rules="")
        self.assertIsNone(TournamentForm(instance=t).fields["rules"].initial)

    def test_detail_page_lists_rules_by_section(self):
        organizer = make_user("org3", User.Role.ORGANIZER)
        today = timezone.localdate()
        t = Tournament.objects.create(name="ج", organizer=organizer, city="الرياض", starts_on=today,
                                      registration_closes=today, rules="المباراة:\n- شوطين كل شوط ٢٠ دقيقة")
        self.client.force_login(organizer)
        response = self.client.get(reverse("tournaments:detail", args=[t.pk]))
        self.assertContains(response, '<div class="t-rules">', html=False)
        self.assertContains(response, "<li>شوطين كل شوط ٢٠ دقيقة</li>", html=False)
