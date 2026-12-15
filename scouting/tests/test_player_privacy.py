from datetime import date

from django.urls import reverse

from scouting import policy, selectors, services
from scouting.models import PlayerPrivacy, ScoutAuditLog

from .helpers import ScoutCase, make_player, open_all


class PrivacyTests(ScoutCase):
    def test_everything_off_by_default(self):
        fresh = make_player("fresh")
        p = policy.privacy(fresh)
        self.assertFalse(p.discoverable or p.share_matches or p.share_sessions or p.share_venue)
        self.assertFalse(policy.can_view(self.scout, fresh))

    def test_privacy_page_saves_and_audits(self):
        fresh = make_player("fresh2")
        self.client.force_login(fresh)
        self.assertEqual(self.client.get(reverse("scouts_me:privacy")).status_code, 200)
        self.client.post(reverse("scouts_me:privacy"), {"discoverable": "on", "show_stats": "on", "accept_contact": "on"})
        p = PlayerPrivacy.objects.get(user=fresh)
        self.assertTrue(p.discoverable)
        self.assertTrue(p.discoverable and p.show_stats and p.accept_contact)
        self.assertTrue(ScoutAuditLog.objects.filter(action="privacy", actor=fresh).exists())

    def test_minor_cannot_turn_on_discovery(self):
        kid = make_player("kid2", dob=date.today().replace(year=date.today().year - 16))
        with self.assertRaises(services.ScoutError):
            services.save_privacy(kid, {"discoverable": True})
        nodob = make_player("nodob2", dob=None)
        with self.assertRaises(services.ScoutError):
            services.save_privacy(nodob, {"discoverable": True})

    def test_minor_hidden_even_if_flag_was_set(self):
        kid = make_player("kid3", dob=date.today().replace(year=date.today().year - 16))
        open_all(kid)  # set directly, bypassing the form
        self.assertFalse(policy.can_view(self.scout, kid))
        self.assertEqual(policy.sharing(kid), (False, False, False))

    def test_upcoming_hidden_without_consent_and_venue_separately(self):
        booking = self.book(days=3)
        open_all(self.player, share_sessions=False)
        self.assertEqual(selectors.activities(self.player), [])
        open_all(self.player, share_sessions=True, share_venue=False)
        rows = selectors.activities(self.player)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["venue"])
        self.client.force_login(self.scout)
        page = self.client.get(reverse("scouting:player", args=["p1"]))
        self.assertNotContains(page, "ملعب الكشافة")
        self.assertContains(page, "المكان ما شاركه اللاعب")
        self.assertNotContains(page, booking.reference)  # booking references and pages are never shown
        self.assertNotContains(page, booking.get_absolute_url())

    def test_revoking_is_immediate(self):
        self.client.force_login(self.scout)
        self.assertEqual(self.client.get(reverse("scouting:player", args=["p1"])).status_code, 200)
        services.save_privacy(self.player, {"discoverable": False})
        self.assertEqual(self.client.get(reverse("scouting:player", args=["p1"])).status_code, 404)

    def test_stats_hidden(self):
        open_all(self.player, show_stats=False)
        self.client.force_login(self.scout)
        self.assertContains(self.client.get(reverse("scouting:player", args=["p1"])), "مخفي أرقامه")

    def test_block_and_unblock(self):
        self.client.force_login(self.player)
        services.block(self.player, self.scout)
        self.assertFalse(policy.can_view(self.scout, self.player))
        block = self.player.blocked_scouts.get()
        self.client.post(reverse("scouts_me:unblock", args=[block.pk]))
        self.assertTrue(policy.can_view(self.scout, self.player))
