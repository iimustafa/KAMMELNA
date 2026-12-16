from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from stadiums.tests import make_user
from teams.models import Membership
from teams.services import create_team

from .models import Fixture, FixtureEvent, Tournament
from .services import (
    TournamentError, add_event, open_registration, record_result, register, remove_event, start, withdraw,
)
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


class PlayerStatsTests(TournamentSetup):
    def setUp(self):
        super().setUp()
        self.enter(2)
        start(self.tournament, by=self.organizer, seed=1)
        self.final = Fixture.objects.get(tournament=self.tournament, round=1)
        record_result(self.final, by=self.organizer, home_score=3, away_score=1)
        self.final.refresh_from_db()
        self.home, self.away = self.final.home, self.final.away
        self.h = [m.player for m in self.home.team.memberships.order_by("pk")]
        self.a = [m.player for m in self.away.team.memberships.order_by("pk")]

    def log(self, entry, kind, player, assist=None, minute=None):
        return add_event(self.final, by=self.organizer, entry=entry, kind=kind, player=player, assist=assist, minute=minute)

    def test_scorers_assisters_and_contributions(self):
        K = FixtureEvent.Kind
        self.log(self.home, K.GOAL, self.h[0], assist=self.h[1], minute=10)
        self.log(self.home, K.GOAL, self.h[0], assist=self.h[2], minute=30)
        self.log(self.home, K.GOAL, self.h[1], assist=self.h[2])
        self.log(self.away, K.OWN_GOAL, self.h[2])
        self.log(self.away, K.YELLOW, self.a[0])
        self.log(self.away, K.RED, self.a[0])
        stats = tournament_stats(self.tournament)
        self.assertEqual([(l.player, l.value, l.bar) for l in stats.scorers], [(self.h[0], 2, 100), (self.h[1], 1, 50)])
        self.assertEqual([(l.player, l.value) for l in stats.assisters], [(self.h[2], 2), (self.h[1], 1)])
        self.assertEqual([(l.player, l.value) for l in stats.contributors], [(self.h[0], 2), (self.h[1], 2), (self.h[2], 2)])
        self.assertEqual((stats.own_goals, stats.yellows, stats.reds), (1, 1, 1))
        self.assertEqual(stats.carded[0].player, self.a[0])

    def test_goals_cannot_exceed_score(self):
        K = FixtureEvent.Kind
        self.log(self.away, K.GOAL, self.a[0])
        with self.assertRaises(TournamentError):
            self.log(self.away, K.GOAL, self.a[1])

    def test_player_must_belong_to_the_right_team(self):
        K = FixtureEvent.Kind
        with self.assertRaises(TournamentError):
            self.log(self.home, K.GOAL, self.a[0])
        with self.assertRaises(TournamentError):
            self.log(self.home, K.GOAL, self.h[0], assist=self.a[1])
        with self.assertRaises(TournamentError):
            self.log(self.home, K.GOAL, self.h[0], assist=self.h[0])
        with self.assertRaises(TournamentError):
            self.log(self.home, K.OWN_GOAL, self.h[0])

    def test_one_red_per_player_and_cards_have_no_assist(self):
        K = FixtureEvent.Kind
        event = self.log(self.home, K.YELLOW, self.h[0], assist=self.h[1])
        self.assertIsNone(event.assist)
        self.log(self.home, K.RED, self.h[0])
        with self.assertRaises(TournamentError):
            self.log(self.home, K.RED, self.h[0])

    def test_only_organizer_and_only_after_result(self):
        K = FixtureEvent.Kind
        with self.assertRaises(TournamentError):
            add_event(self.final, by=self.h[0], entry=self.home, kind=K.GOAL, player=self.h[0])
        event = self.log(self.home, K.GOAL, self.h[0])
        with self.assertRaises(TournamentError):
            remove_event(event, by=self.h[0])
        remove_event(event, by=self.organizer)
        self.assertFalse(FixtureEvent.objects.exists())

    def test_pages(self):
        self.client.force_login(self.organizer)
        url = reverse("tournaments:fixture", args=[self.tournament.pk, self.final.pk])
        self.assertContains(self.client.get(url), "سجّل حدث")
        self.client.post(reverse("tournaments:add_event", args=[self.tournament.pk, self.final.pk]),
                         {"side": "home", "kind": "goal", "player": self.h[0].pk, "assist": self.h[1].pk, "minute": "12"})
        event = FixtureEvent.objects.get()
        self.assertEqual((event.player, event.assist, event.minute), (self.h[0], self.h[1], 12))
        detail = self.client.get(reverse("tournaments:detail", args=[self.tournament.pk]))
        self.assertContains(detail, "الهدّاف")
        self.assertContains(detail, "صانع الألعاب")
        self.client.force_login(self.h[0])
        self.assertNotContains(self.client.get(url), "سجّل حدث")
        self.client.post(reverse("tournaments:remove_event", args=[self.tournament.pk, self.final.pk, event.pk]))
        self.assertTrue(FixtureEvent.objects.exists())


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
        from .rules import DEFAULT_RULES, parse_rules
        from .views import TournamentForm

        self.assertEqual(TournamentForm().fields["rules"].initial, DEFAULT_RULES)
        self.assertEqual(len(parse_rules(DEFAULT_RULES)), 4)
        organizer = make_user("org2", User.Role.ORGANIZER)
        today = timezone.localdate()
        t = Tournament.objects.create(name="ب", organizer=organizer, city="الرياض", starts_on=today, registration_closes=today, rules="")
        self.assertIsNone(TournamentForm(instance=t).fields["rules"].initial)
