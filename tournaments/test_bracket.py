"""Phase 5: the knockout bracket generator, byes, seeding, preview/confirm and resets."""
from django.test import SimpleTestCase
from django.urls import reverse

from . import bracket as bk
from . import services
from .models import Fixture, Tournament, TournamentLog
from .services import TournamentError
from .testutils import CupCase


class FakeEntry:
    def __init__(self, pk, seed=None):
        self.pk, self.seed = pk, seed


class PlanTests(SimpleTestCase):
    def test_seed_order(self):
        self.assertEqual(bk.seed_order(4), [1, 4, 2, 3])
        self.assertEqual(bk.seed_order(8), [1, 8, 4, 5, 2, 7, 3, 6])
        with self.assertRaises(bk.BracketError):
            bk.seed_order(6)

    def check(self, count):
        entries = [FakeEntry(i + 1) for i in range(count)]
        size, games = bk.plan(entries)
        placed = [g[1].pk for g in games] + [g[2].pk for g in games if g[2]]
        self.assertEqual(sorted(placed), list(range(1, count + 1)), "every team exactly once")
        self.assertEqual(size, bk.bracket_size_for(count))
        self.assertEqual(len(games), size // 2)
        byes = [g for g in games if g[2] is None]
        self.assertEqual(len(byes), size - count)
        for _, home, away in games:
            self.assertIsNotNone(home, "no empty game")
            self.assertNotEqual(home.pk, getattr(away, "pk", None))
        return size, games

    def test_powers_of_two(self):
        for count in (2, 4, 8, 16, 32):
            size, games = self.check(count)
            self.assertEqual(size, count)
            self.assertTrue(all(g[2] for g in games))

    def test_other_counts_use_byes(self):
        for count in (3, 5, 6, 7, 9, 12, 17, 31):
            self.check(count)

    def test_top_seeds_get_the_byes(self):
        _, games = bk.plan([FakeEntry(i + 1) for i in range(6)])  # seeds 1..6 in an 8 bracket
        self.assertEqual(sorted(g[1].pk for g in games if g[2] is None), [1, 2])
        first = games[0]
        self.assertEqual((first[1].pk, first[2]), (1, None))

    def test_random_order_is_reproducible(self):
        entries = [FakeEntry(i) for i in range(1, 9)]
        a = bk.order_entries(entries, seeding="random", seed=42)
        b = bk.order_entries(list(reversed(entries)), seeding="random", seed=42)
        self.assertEqual([e.pk for e in a], [e.pk for e in b])

    def test_manual_seeds(self):
        entries = [FakeEntry(1, seed=3), FakeEntry(2, seed=1), FakeEntry(3), FakeEntry(4, seed=2)]
        self.assertEqual([e.pk for e in bk.order_entries(entries, seeding="manual")], [2, 4, 1, 3])
        with self.assertRaises(bk.BracketError):
            bk.order_entries([FakeEntry(1, seed=1), FakeEntry(2, seed=1)], seeding="manual")

    def test_duplicate_team_rejected(self):
        same = FakeEntry(1)
        with self.assertRaises(bk.BracketError):
            bk.plan([same, same])


class DrawTests(CupCase):
    max_teams = 32

    def assert_bracket(self, count):
        self.enter(count)
        self.draw()
        size = bk.bracket_size_for(count)
        self.assertEqual(self.t.bracket_size, size)
        self.assertEqual(self.t.status, Tournament.Status.UPCOMING)
        self.assertEqual(Fixture.objects.filter(tournament=self.t).count(), size - 1)
        first = self.round(1)
        ids = [f.home_id for f in first] + [f.away_id for f in first if f.away_id]
        self.assertEqual(len(ids), len(set(ids)), "no team placed twice")
        self.assertEqual(len(ids), count)
        self.assertEqual(sum(f.is_bye for f in first), size - count)

    def test_4_teams(self):
        self.assert_bracket(4)

    def test_8_teams(self):
        self.assert_bracket(8)

    def test_16_teams(self):
        self.assert_bracket(16)

    def test_byes_advance_to_round_two(self):
        self.assert_bracket(5)
        second = self.round(2)
        self.assertEqual(sum(bool(f.home_id) + bool(f.away_id) for f in second), 3)
        for f in self.round(1):
            if f.is_bye:
                self.assertEqual((f.status, f.winner_id), (Fixture.Status.COMPLETED, f.home_id))

    def test_min_teams(self):
        Tournament.objects.filter(pk=self.t.pk).update(min_teams=4)
        self.t.refresh_from_db()
        self.enter(3)
        with self.assertRaisesMessage(TournamentError, "4"):
            services.preview(self.t, by=self.organizer)

    def test_preview_saves_nothing_and_confirm_matches_it(self):
        _, entries = self.enter(6)
        plan = services.preview(self.t, by=self.organizer, seed=99)
        self.assertFalse(Fixture.objects.filter(tournament=self.t).exists())
        services.confirm_draw(self.t, by=self.organizer, seed=plan["seed"], signature=plan["signature"])
        for slot, home, away in plan["games"]:
            fixture = Fixture.objects.get(tournament=self.t, round=1, slot=slot)
            self.assertEqual((fixture.home_id, fixture.away_id), (home.pk, away.pk if away else None))

    def test_confirm_rejects_a_stale_preview(self):
        teams, entries = self.enter(4)
        plan = services.preview(self.t, by=self.organizer, seed=5)
        services.withdraw(self.t, teams[0], by=teams[0].captain)
        with self.assertRaisesMessage(TournamentError, "تغيّرت"):
            services.confirm_draw(self.t, by=self.organizer, seed=plan["seed"], signature=plan["signature"])

    def test_no_second_draw_and_only_organizer(self):
        teams, _ = self.enter(4)
        with self.assertRaises(TournamentError):
            services.preview(self.t, by=teams[0].captain)
        self.draw()
        with self.assertRaises(TournamentError):
            services.confirm_draw(self.t, by=self.organizer, seed=1)

    def test_manual_seeding_places_one_against_last(self):
        Tournament.objects.filter(pk=self.t.pk).update(seeding="manual")
        self.t.refresh_from_db()
        _, entries = self.enter(4)
        services.set_seeds(self.t, by=self.organizer, seeds={e.pk: i + 1 for i, e in enumerate(entries)})
        with self.assertRaisesMessage(TournamentError, "مختلف"):
            services.set_seeds(self.t, by=self.organizer, seeds={entries[0].pk: 1, entries[1].pk: 1})
        self.draw()
        first = self.round(1)
        self.assertEqual((first[0].home_id, first[0].away_id), (entries[0].pk, entries[3].pk))
        self.assertEqual((first[1].home_id, first[1].away_id), (entries[1].pk, entries[2].pk))

    def test_reset_rules(self):
        self.enter(4)
        self.draw()
        services.reset_draw(self.t, by=self.organizer)  # no results yet: allowed straight away
        self.t.refresh_from_db()
        self.assertEqual((self.t.status, self.t.bracket_size), (Tournament.Status.CLOSED, None))
        self.draw(seed=3)
        self.play_round(1)
        with self.assertRaisesMessage(TournamentError, "اكتب اسم البطولة"):
            services.reset_draw(self.t, by=self.organizer)
        services.reset_draw(self.t, by=self.organizer, confirm_name=self.t.name)
        snapshot = TournamentLog.objects.filter(tournament=self.t, action="draw_reset").first()
        self.assertTrue(any(f["status"] == "completed" and f["round"] == 1 for f in snapshot.data["fixtures"]))

    def test_no_reset_once_finished(self):
        self.enter(2)
        self.draw()
        self.play_round(1)
        with self.assertRaises(TournamentError):
            services.reset_draw(self.t, by=self.organizer, confirm_name=self.t.name)

    def test_bracket_page_preview_and_confirm(self):
        self.enter(3)
        self.client.force_login(self.organizer)
        response = self.client.get(reverse("tournaments:bracket", args=[self.t.pk]) + "?seed=11")
        self.assertContains(response, "معاينة القرعة")
        plan = response.context["preview"]
        self.client.post(reverse("tournaments:draw", args=[self.t.pk]), {"seed": plan["seed"], "signature": plan["signature"]})
        self.t.refresh_from_db()
        self.assertEqual(self.t.bracket_size, 4)
        self.assertContains(self.client.get(reverse("tournaments:bracket", args=[self.t.pk])), "النهائي")

    def test_notifies_teams_when_published(self):
        teams, _ = self.enter(2)
        with self.captureOnCommitCallbacks(execute=True):
            self.draw()
        from notifications.models import Notification

        self.assertTrue(Notification.objects.filter(user=teams[0].captain, event="tournament.bracket").exists())
