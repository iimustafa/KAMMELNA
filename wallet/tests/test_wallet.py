import json
import time
from unittest import mock

from django.core import signing
from django.urls import reverse

from accounts.models import User
from wallet import data, services
from wallet.models import WalletPass

from .helpers import SITE, WalletCase


class PermissionTests(WalletCase):
    def test_scouts_and_owners_have_no_card(self):
        scout = User.objects.create_user("w_scout", "w_scout@test.local", "pw-123456", role=User.Role.SCOUT)
        owner = User.objects.create_user("w_owner", "w_owner@test.local", "pw-123456", role=User.Role.STADIUM_OWNER)
        for user in (scout, owner):
            self.assertIsNone(services.panel(user))

    def test_logged_in_add_page_uses_the_signed_in_player(self):
        self.assertEqual(self.client.get(reverse("wallet_me:add")).status_code, 302)
        self.client.force_login(self.player)
        response = self.client.get(reverse("wallet_me:add") + f"?user={self.other.pk}")
        record = WalletPass.objects.get(user=self.player)
        self.assertTrue(response["Location"].endswith(reverse("wallet:card", args=[record.serial, record.card_key])))
        self.assertFalse(WalletPass.objects.filter(user=self.other).exists())


class CardContentTests(WalletCase):
    def test_only_shareable_fields(self):
        self.player.phone = "+966500000777"
        self.player.save()
        card = data.content(self.player)
        text = json.dumps(card.__dict__, ensure_ascii=False)
        for secret in ("w_player@test.local", "500000777", str(self.player.pk) + '"'):
            self.assertNotIn(secret, text)
        self.assertTrue(card.serial.startswith("KM-"))
        self.assertIsNone(card.rating)  # no ratings yet: unavailable, not 0
        self.assertEqual(card.missing, ["صورة شخصية"])

    def test_membership_is_stable(self):
        first = data.membership(self.player)
        self.assertEqual(data.membership(self.player).serial, first.serial)
        self.assertEqual(WalletPass.objects.filter(user=self.player).count(), 1)
        self.assertNotEqual(first.serial, str(self.player.pk))


class PageTests(WalletCase):
    def test_section_on_own_passport_only(self):
        self.client.force_login(self.player)
        mine = self.client.get(reverse("passport", args=["w_player"]))
        self.assertContains(mine, "جوازي الرقمي")
        self.assertContains(mine, "صوّر الرمز بجوالك")
        self.assertContains(mine, "إضافة إلى الشاشة الرئيسية")
        self.assertNotContains(mine, "Apple Wallet")
        self.assertNotContains(mine, "Google Wallet")
        theirs = self.client.get(reverse("passport", args=["w_other"]))
        self.assertNotContains(theirs, "جوازي الرقمي")


IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15 Version/19.0 Mobile/15E148 Safari/604.1"
ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36"


class PhoneLinkTests(WalletCase):
    def link_path(self, user=None):
        return services.phone_link(user or self.player)[len(SITE):]

    def test_scan_opens_own_card_without_login(self):
        path = self.link_path()
        record = WalletPass.objects.get(user=self.player)
        for agent in (IPHONE, ANDROID, "Mozilla/5.0 (Macintosh)"):
            response = self.client.get(path, HTTP_USER_AGENT=agent)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response["Location"].endswith(reverse("wallet:card", args=[record.serial, record.card_key])))

    def test_link_hides_the_database_id(self):
        token = self.link_path().rstrip("/").rsplit("/", 1)[-1]
        payload = signing.loads(token, salt=services.PHONE_LINK_SALT)
        self.assertEqual(set(payload), {"s"})

    def test_tampered_or_expired_link_is_refused(self):
        path = self.link_path()
        self.assertEqual(self.client.get(path[:-3] + "xx/", HTTP_USER_AGENT=IPHONE).status_code, 410)
        with mock.patch("wallet.services.PHONE_LINK_MINUTES", 0), mock.patch("django.core.signing.time.time", return_value=time.time() + 120):
            expired = self.client.get(path, HTTP_USER_AGENT=IPHONE)
        self.assertContains(expired, "الرمز انتهى", status_code=410)

    def test_link_for_an_unknown_card_is_refused(self):
        token = signing.dumps({"s": "KM-NOTREAL1"}, salt=services.PHONE_LINK_SALT)
        self.assertEqual(self.client.get(reverse("wallet:add", args=[token]), HTTP_USER_AGENT=IPHONE).status_code, 410)


class HomeScreenCardTests(WalletCase):
    def card_path(self, user=None):
        record = data.membership(user or self.player)
        return reverse("wallet:card", args=[record.serial, record.card_key]), record

    def test_card_page_with_secret_link(self):
        path, record = self.card_path()
        response = self.client.get(path, HTTP_USER_AGENT=IPHONE)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "سالم الحربي")
        self.assertContains(response, record.serial)
        self.assertContains(response, "إضافة إلى الشاشة الرئيسية")
        self.assertContains(response, 'rel="apple-touch-icon"')
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn("private", response["Cache-Control"])
        self.assertNotContains(response, "w_player@test.local")

    def test_wrong_key_or_other_card_is_404(self):
        path, record = self.card_path()
        self.assertEqual(self.client.get(reverse("wallet:card", args=[record.serial, "guess"])).status_code, 404)
        other = data.membership(self.other)
        self.assertEqual(self.client.get(reverse("wallet:card", args=[record.serial, other.card_key])).status_code, 404)

    def test_reset_retires_old_links(self):
        path, _ = self.card_path()
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(reverse("wallet_me:card_reset")).status_code, 405)
        self.client.post(reverse("wallet_me:card_reset"))
        self.assertEqual(self.client.get(path).status_code, 404)
        new_path, _ = self.card_path()
        self.assertEqual(self.client.get(new_path).status_code, 200)

    def test_reset_needs_login(self):
        path, _ = self.card_path()
        self.assertEqual(self.client.post(reverse("wallet_me:card_reset")).status_code, 302)
        self.assertEqual(self.client.get(path).status_code, 200)

    def test_card_reflects_latest_data(self):
        path, _ = self.card_path()
        self.player.first_name = "سلمان"
        self.player.save()
        self.assertContains(self.client.get(path), "سلمان الحربي")

    def test_manifest_icon_and_worker(self):
        path, record = self.card_path()
        manifest = self.client.get(reverse("wallet:card_manifest", args=[record.serial, record.card_key]))
        info = json.loads(manifest.content)
        self.assertEqual(info["start_url"], path)
        self.assertEqual(info["display"], "standalone")
        self.assertEqual(self.client.get(reverse("wallet:card_manifest", args=[record.serial, "x"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("wallet:icon", args=[180]))["Content-Type"], "image/png")
        self.assertEqual(self.client.get(reverse("wallet:icon", args=[999])).status_code, 404)
        worker = self.client.get(reverse("wallet:card_worker"))
        self.assertEqual(worker["Content-Type"], "application/javascript")

    def test_photo_needs_the_secret_link(self):
        path, record = self.card_path()
        self.assertEqual(self.client.get(reverse("wallet:picture", args=[record.serial, record.card_key]))["Content-Type"], "image/png")
        self.assertEqual(self.client.get(reverse("wallet:picture", args=[record.serial, "guess"])).status_code, 404)

    def test_scout_has_no_card_page(self):
        scout = User.objects.create_user("w_scout2", "w_scout2@test.local", "pw-123456", role=User.Role.SCOUT)
        record = WalletPass.objects.create(user=scout)
        self.assertEqual(self.client.get(reverse("wallet:card", args=[record.serial, record.card_key])).status_code, 404)


class CardQrTests(WalletCase):
    """Scanning the code on the card opens the card itself, not the player's passport."""

    def test_card_code_opens_the_same_card(self):
        import segno

        record = data.membership(self.player)
        path = reverse("wallet:card", args=[record.serial, record.card_key])
        response = self.client.get(path, HTTP_HOST="localhost:8000")
        self.assertEqual(response.status_code, 200)
        expected = segno.make(f"http://localhost:8000{path}", error="m").svg_data_uri(dark="#111018", light="#ffffff", border=2)
        self.assertEqual(response.context["qr"], expected)
        passport = segno.make(data.content(self.player, record).passport_url, error="m").svg_data_uri(
            dark="#111018", light="#ffffff", border=2)
        self.assertNotEqual(response.context["qr"], passport)

    def test_preview_on_the_passport_page_uses_the_card_link(self):
        import segno

        panel = services.panel(self.player)
        expected = segno.make(services.card_url(panel["record"]), error="m").svg_data_uri(dark="#ffffff", light=None, border=0)
        self.assertEqual(panel["qr"], expected)

    def test_retired_card_link_stops_working(self):
        record = data.membership(self.player)
        old = reverse("wallet:card", args=[record.serial, record.card_key])
        services.reset_card_key(self.player)
        self.assertEqual(self.client.get(old).status_code, 404)

    def test_site_address_keeps_https_behind_a_tunnel(self):
        from django.test import RequestFactory, override_settings

        with override_settings(SITE_URL="https://localhost:8000"):
            request = RequestFactory().get("/x/", HTTP_HOST="localhost:8000")
            self.assertEqual(services.link_here(request, "/wallet/card/a/b/"), "https://localhost:8000/wallet/card/a/b/")
            other = RequestFactory().get("/x/", HTTP_HOST="127.0.0.1")
            self.assertEqual(services.link_here(other, "/c/"), "http://127.0.0.1/c/")
