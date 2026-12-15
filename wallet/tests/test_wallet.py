import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from unittest import mock

import jwt
from cryptography.hazmat.primitives.serialization import pkcs7
from django.test import override_settings
from django.urls import reverse

from accounts.models import User
from wallet import apple, data, google, services
from wallet.models import AppleDevice, AppleRegistration, WalletPass

from .helpers import PASS_TYPE, WalletCase


def unzip(package):
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


class PermissionTests(WalletCase):
    def test_anonymous_cannot_generate(self):
        with self.configured:
            for response in (self.client.get(reverse("wallet_me:apple")), self.client.post(reverse("wallet_me:google"))):
                self.assertEqual(response.status_code, 302)
                self.assertIn("/accounts/login", response["Location"])
        self.assertFalse(WalletPass.objects.exists())

    def test_endpoints_only_ever_use_the_signed_in_player(self):
        self.client.force_login(self.player)
        with self.configured:
            response = self.client.get(reverse("wallet_me:apple") + f"?user={self.other.pk}&username=w_other")
        self.assertEqual(response.status_code, 200)
        files = unzip(response.content)
        self.assertEqual(json.loads(files["pass.json"])["generic"]["primaryFields"][0]["value"], "سالم الحربي")
        self.assertFalse(WalletPass.objects.filter(user=self.other).exists())

    def test_google_save_is_post_only(self):
        self.client.force_login(self.player)
        with self.configured:
            self.assertEqual(self.client.get(reverse("wallet_me:google")).status_code, 405)

    def test_scouts_and_owners_have_no_card(self):
        scout = User.objects.create_user("w_scout", "w_scout@test.local", "pw-123456", role=User.Role.SCOUT)
        owner = User.objects.create_user("w_owner", "w_owner@test.local", "pw-123456", role=User.Role.STADIUM_OWNER)
        with self.configured:
            for user in (scout, owner):
                with self.assertRaises(services.WalletUnavailable):
                    services.apple_pass(user)
                self.assertIsNone(services.panel(user))

    def test_device_endpoints_need_the_pass_token(self):
        record = data.membership(self.player)
        url = reverse("wallet:apple_latest", args=[PASS_TYPE, record.serial])
        with self.configured:
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION="ApplePass wrong-token").status_code, 401)
            other = data.membership(self.other)  # another player's token can't open this pass
            self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION=f"ApplePass {other.auth_token}").status_code, 401)
            self.assertEqual(self.client.get(url, HTTP_AUTHORIZATION=f"ApplePass {record.auth_token}").status_code, 200)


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


class AppleTests(WalletCase):
    def test_pkpass_is_a_signed_passkit_package(self):
        with self.configured:
            record, package = services.apple_pass(self.player)
        files = unzip(package)
        for name in ("pass.json", "manifest.json", "signature", "icon.png", "icon@2x.png", "logo.png", "thumbnail@2x.png"):
            self.assertIn(name, files)
        manifest = json.loads(files["manifest.json"])
        self.assertEqual(set(manifest), set(files) - {"manifest.json", "signature"})
        for name, digest in manifest.items():
            self.assertEqual(hashlib.sha1(files[name]).hexdigest(), digest)
        signers = pkcs7.load_der_pkcs7_certificates(files["signature"])
        self.assertEqual({c.subject.rfc4514_string() for c in signers}, {f"CN=Pass Type ID: {PASS_TYPE}", "CN=Test WWDR"})

        info = json.loads(files["pass.json"])
        self.assertEqual(info["formatVersion"], 1)
        self.assertEqual(info["passTypeIdentifier"], PASS_TYPE)
        self.assertEqual(info["teamIdentifier"], "TEAM123456")
        self.assertEqual(info["serialNumber"], record.serial)
        self.assertEqual(info["authenticationToken"], record.auth_token)
        self.assertEqual(info["webServiceURL"], "https://kammelna.test/wallet/apple")
        keys = {f["key"] for f in info["generic"]["auxiliaryFields"]}
        self.assertEqual(keys, {"played", "mvp"})  # no rating yet, no goals/assists ever
        self.assertEqual(info["barcodes"][0]["message"], "https://kammelna.test/p/w_player/")
        self.assertIsNotNone(WalletPass.objects.get(pk=record.pk).apple_downloaded_at)

    @unittest.skipUnless(shutil.which("openssl"), "openssl not installed")
    def test_signature_verifies_with_openssl(self):
        with self.configured:
            _, package = services.apple_pass(self.player)
        files = unzip(package)
        with tempfile.TemporaryDirectory() as folder:
            for name in ("manifest.json", "signature"):
                with open(os.path.join(folder, name), "wb") as handle:
                    handle.write(files[name])
            result = subprocess.run(["openssl", "cms", "-verify", "-binary", "-inform", "DER", "-in", "signature",
                                     "-content", "manifest.json", "-CAfile", self.material["wwdr"], "-purpose", "any",
                                     "-out", os.devnull], cwd=folder, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode())

    def test_missing_configuration_is_reported_not_raised(self):
        self.client.force_login(self.player)
        with override_settings(APPLE_WALLET_CERT_PATH=""):
            self.assertIn("APPLE_WALLET_CERT_PATH", apple.config_problem())
            response = self.client.get(reverse("wallet_me:apple"), follow=True)
        self.assertContains(response, "Apple Wallet مو مفعّل")
        self.assertEqual(response.status_code, 200)

    def test_missing_certificate_file(self):
        with self.configured, override_settings(APPLE_WALLET_WWDR_PATH="/nope/wwdr.pem"):
            self.assertIn("APPLE_WALLET_WWDR_PATH", apple.config_problem())
            with self.assertRaises(services.WalletUnavailable):
                services.apple_pass(self.player)

    def test_wrong_certificate_password(self):
        with self.configured, override_settings(APPLE_WALLET_CERT_PASSWORD="wrong"):
            with self.assertRaises(services.WalletUnavailable) as raised:
                services.apple_pass(self.player)
        self.assertNotIn("wrong", str(raised.exception))

    def test_no_web_service_without_https(self):
        with self.configured, override_settings(APPLE_WALLET_WEB_SERVICE_URL="", SITE_URL="http://127.0.0.1:8000"):
            _, package = services.apple_pass(self.player)
        info = json.loads(unzip(package)["pass.json"])
        self.assertNotIn("webServiceURL", info)
        self.assertNotIn("authenticationToken", info)

    def test_web_service_registration_flow(self):
        with self.configured:
            record, _ = services.apple_pass(self.player)
            auth = {"HTTP_AUTHORIZATION": f"ApplePass {record.auth_token}"}
            url = reverse("wallet:apple_registration", args=["device-1", PASS_TYPE, record.serial])
            body = json.dumps({"pushToken": "abc123"})
            self.assertEqual(self.client.post(url, body, content_type="application/json", **auth).status_code, 201)
            self.assertEqual(self.client.post(url, body, content_type="application/json", **auth).status_code, 200)
            listing = reverse("wallet:apple_updatable", args=["device-1", PASS_TYPE])
            response = self.client.get(listing)
            self.assertEqual(response.json()["serialNumbers"], [record.serial])
            tag = response.json()["lastUpdated"]
            self.assertEqual(self.client.get(listing + f"?passesUpdatedSince={tag}").status_code, 204)
            self.assertEqual(self.client.delete(url, **auth).status_code, 200)
            self.assertFalse(AppleRegistration.objects.exists())
            self.assertFalse(AppleDevice.objects.exists())
            self.assertEqual(self.client.post(reverse("wallet:apple_log"), json.dumps({"logs": ["x"]}),
                                              content_type="application/json").status_code, 200)

    def test_latest_pass_honours_if_modified_since(self):
        with self.configured:
            record, _ = services.apple_pass(self.player)
            url = reverse("wallet:apple_latest", args=[PASS_TYPE, record.serial])
            auth = {"HTTP_AUTHORIZATION": f"ApplePass {record.auth_token}"}
            first = self.client.get(url, **auth)
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first["Content-Type"], "application/vnd.apple.pkpass")
            again = self.client.get(url, HTTP_IF_MODIFIED_SINCE=first["Last-Modified"], **auth)
            self.assertEqual(again.status_code, 304)


@mock.patch("wallet.google._access_token", return_value="test-token")
class GoogleTests(WalletCase):
    def test_object_data(self, _token):
        with self.configured:
            card = data.content(self.player)
            obj = google.generic_object(card)
        self.assertEqual(obj["id"], f"3388000000000000000.{card.serial}")
        self.assertEqual(obj["classId"], "3388000000000000000.kammelna_player_passport")
        self.assertEqual(obj["header"]["defaultValue"]["value"], "سالم الحربي")
        self.assertEqual(obj["barcode"]["value"], "https://kammelna.test/p/w_player/")
        ids = [m["id"] for m in obj["textModulesData"]]
        self.assertNotIn("rating", ids)  # unavailable is left off, not 0
        self.assertIn("city", ids)
        self.assertTrue(obj["logo"]["sourceUri"]["uri"].startswith(f"https://kammelna.test/wallet/img/{card.serial}.png"))

    def test_save_url_is_a_valid_signed_jwt(self, _token):
        self.client.force_login(self.player)
        calls = []

        def fake_http(method, url, body=None, headers=None):
            calls.append((method, url.rsplit("/", 1)[-1]))
            return (404, {}) if method == "GET" else (200, {})
        with self.configured, mock.patch("wallet.google._http", side_effect=fake_http):
            response = self.client.post(reverse("wallet_me:google"))
            expected_class = google.class_id()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(google.SAVE_URL))
        token = response["Location"][len(google.SAVE_URL):]
        claims = jwt.decode(token, self.material["google_public"], algorithms=["RS256"], audience="google")
        self.assertEqual(claims["typ"], "savetowallet")
        self.assertEqual(claims["iss"], "wallet@test.iam.gserviceaccount.com")
        self.assertEqual(claims["origins"], ["https://kammelna.test"])
        record = WalletPass.objects.get(user=self.player)
        self.assertEqual(claims["payload"]["genericObjects"], [{"id": f"3388000000000000000.{record.serial}", "classId": expected_class}])
        self.assertIn(("POST", "genericClass"), calls)
        self.assertIn(("POST", "genericObject"), calls)
        self.assertIsNotNone(record.google_link_issued_at)
        self.assertEqual(record.google_fingerprint, record.fingerprint)

    def test_api_down_falls_back_to_full_link(self, _token):
        with self.configured, mock.patch("wallet.google._http", side_effect=google.GoogleWalletError("down")):
            url = services.google_link(self.player)
            claims = jwt.decode(url[len(google.SAVE_URL):], self.material["google_public"], algorithms=["RS256"], audience="google")
            self.assertEqual(claims["payload"]["genericClasses"][0]["id"], google.class_id())
        self.assertEqual(claims["payload"]["genericObjects"][0]["header"]["defaultValue"]["value"], "سالم الحربي")

    def test_missing_credentials(self, _token):
        self.client.force_login(self.player)
        with override_settings(GOOGLE_WALLET_ISSUER_ID="", GOOGLE_WALLET_SERVICE_ACCOUNT_FILE=""):
            self.assertFalse(google.is_configured())
            response = self.client.post(reverse("wallet_me:google"), follow=True)
        self.assertContains(response, "Google Wallet مو مفعّل")
        with self.configured, override_settings(GOOGLE_WALLET_SERVICE_ACCOUNT_FILE="/nope.json"):
            self.assertIn("حساب الخدمة", google.config_problem())

    def test_anonymous_rejected(self, _token):
        with self.configured:
            response = self.client.post(reverse("wallet_me:google"))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(WalletPass.objects.exists())

    def test_picture_endpoint(self, _token):
        record = data.membership(self.player)
        response = self.client.get(reverse("wallet:picture", args=[record.serial]))
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(self.client.get(reverse("wallet:picture", args=["KM-NOPE0000"])).status_code, 404)


@mock.patch("wallet.google._access_token", return_value="test-token")
class SyncTests(WalletCase):
    def issue_google(self):
        with mock.patch("wallet.google._http", return_value=(200, {})):
            services.google_link(self.player)

    def test_profile_change_updates_card_and_google(self, _token):
        with self.configured:
            self.issue_google()
            before = WalletPass.objects.get(user=self.player)
            patches = []
            with mock.patch("wallet.google._http", side_effect=lambda m, u, b=None, h=None: (patches.append((m, json.loads(b))), (200, {}))[1]), \
                    self.captureOnCommitCallbacks(execute=True):
                self.player.first_name = "سلمان"
                self.player.save()
            after = WalletPass.objects.get(user=self.player)
        self.assertNotEqual(before.fingerprint, after.fingerprint)
        self.assertGreater(after.content_updated_at, before.content_updated_at)
        self.assertEqual(patches[0][0], "PATCH")
        self.assertEqual(patches[0][1]["header"]["defaultValue"]["value"], "سلمان الحربي")
        self.assertEqual(after.google_fingerprint, after.fingerprint)
        self.assertEqual(data.content(self.player).name, "سلمان الحربي")

    def test_unchanged_content_makes_no_calls(self, _token):
        with self.configured:
            self.issue_google()
            with mock.patch("wallet.google._http") as http, self.captureOnCommitCallbacks(execute=True):
                self.player.profile.save()  # nothing on the card changed
            http.assert_not_called()

    def test_failed_update_does_not_break_profile_save(self, _token):
        with self.configured:
            self.issue_google()
            with mock.patch("wallet.google._http", side_effect=google.GoogleWalletError("boom")), \
                    self.captureOnCommitCallbacks(execute=True):
                self.player.profile.position = "fwd"
                self.player.profile.save()
        self.player.profile.refresh_from_db()
        self.assertEqual(self.player.profile.position, "fwd")
        record = WalletPass.objects.get(user=self.player)
        self.assertIn("google", record.last_sync_error)
        self.assertNotEqual(record.google_fingerprint, record.fingerprint)  # retried on the next sync

    def test_apple_devices_are_pushed_on_change(self, _token):
        with self.configured:
            record, _ = services.apple_pass(self.player)
            device = AppleDevice.objects.create(library_id="dev", push_token="tok")
            AppleRegistration.objects.create(device=device, wallet_pass=record)
            with mock.patch("wallet.apple.push", return_value=1) as push, self.captureOnCommitCallbacks(execute=True):
                self.player.profile.city = "جدة"
                self.player.profile.save()
            push.assert_called_once_with(["tok"])
            with mock.patch("wallet.apple.push", side_effect=RuntimeError("apns down")), self.captureOnCommitCallbacks(execute=True):
                self.player.profile.city = "الدمام"
                self.player.profile.save()  # still saves
        self.assertIn("apple", WalletPass.objects.get(pk=record.pk).last_sync_error)

    def test_players_without_a_card_are_not_touched(self, _token):
        with mock.patch("wallet.services.sync") as sync, self.captureOnCommitCallbacks(execute=True):
            self.other.first_name = "جديد"
            self.other.save()
        sync.assert_not_called()

    def test_duplicate_generation_keeps_one_card(self, _token):
        with self.configured:
            first, _ = services.apple_pass(self.player)
            second, _ = services.apple_pass(self.player)
            self.issue_google()
        self.assertEqual(first.serial, second.serial)
        self.assertEqual(WalletPass.objects.filter(user=self.player).count(), 1)

    def test_sync_all_command(self, _token):
        from io import StringIO

        from django.core.management import call_command

        data.membership(self.player)
        out = StringIO()
        call_command("sync_wallet_passes", stdout=out)
        self.assertIn("card(s) updated", out.getvalue())


class PageTests(WalletCase):
    def test_section_on_own_passport_only(self):
        self.client.force_login(self.player)
        mine = self.client.get(reverse("passport", args=["w_player"]))
        self.assertContains(mine, "جوازي الرقمي")
        self.assertNotContains(mine, "مو مفعّلة")  # nothing configured: no "not enabled" notice, just the card
        self.assertContains(mine, "صوّر الرمز بجوالك")  # the home-screen card works without any wallet
        self.assertNotContains(mine, reverse("wallet_me:apple"))
        theirs = self.client.get(reverse("passport", args=["w_other"]))
        self.assertNotContains(theirs, "جوازي الرقمي")

    def test_buttons_when_configured(self):
        self.client.force_login(self.player)
        with self.configured, mock.patch("wallet.google._http"):
            page = self.client.get(reverse("passport", args=["w_player"]))
        self.assertContains(page, reverse("wallet_me:apple"))
        self.assertContains(page, reverse("wallet_me:google"))
        self.assertContains(page, "Apple Wallet")
        self.assertNotContains(page, "مو مفعّلة")


IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15 Version/19.0 Mobile/15E148 Safari/604.1"


class PhoneLinkTests(WalletCase):
    def link_path(self, user=None):
        with self.configured:
            url = services.phone_link(user or self.player)
        return url[len("https://kammelna.test"):]

    def test_iphone_scan_gets_own_pass_without_login(self):
        path = self.link_path()
        with self.configured:
            response = self.client.get(path, HTTP_USER_AGENT=IPHONE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/vnd.apple.pkpass")
        info = json.loads(unzip(response.content)["pass.json"])
        self.assertEqual(info["serialNumber"], WalletPass.objects.get(user=self.player).serial)

    def test_link_hides_the_database_id(self):
        from django.core import signing

        token = self.link_path().rstrip("/").rsplit("/", 1)[-1]
        payload = signing.loads(token, salt=services.PHONE_LINK_SALT)
        self.assertEqual(set(payload), {"s"})

    def test_tampered_or_expired_link_is_refused(self):
        path = self.link_path()
        with self.configured:
            tampered = self.client.get(path[:-3] + "xx/", HTTP_USER_AGENT=IPHONE)
            self.assertEqual(tampered.status_code, 410)
            self.assertNotEqual(tampered.get("Content-Type"), "application/vnd.apple.pkpass")
            with mock.patch("wallet.services.PHONE_LINK_MINUTES", 0), mock.patch("django.core.signing.time.time", return_value=__import__("time").time() + 120):
                expired = self.client.get(path, HTTP_USER_AGENT=IPHONE)
        self.assertEqual(expired.status_code, 410)
        self.assertContains(expired, "الرمز انتهى", status_code=410)

    def test_link_for_a_scout_or_unknown_card_is_refused(self):
        from django.core import signing

        token = signing.dumps({"s": "KM-NOTREAL1"}, salt=services.PHONE_LINK_SALT)
        with self.configured:
            self.assertEqual(self.client.get(reverse("wallet:add", args=[token]), HTTP_USER_AGENT=IPHONE).status_code, 410)

    def test_desktop_and_unconfigured_show_choices(self):
        path = self.link_path()
        with self.configured:
            page = self.client.get(path, HTTP_USER_AGENT="Mozilla/5.0 (Macintosh)")
        self.assertContains(page, "?card=apple")
        self.assertContains(page, "افتح هالصفحة من جوالك")
        with self.configured:
            direct = self.client.get(path + "?card=apple", HTTP_USER_AGENT="Mozilla/5.0 (Macintosh)")
        self.assertEqual(direct["Content-Type"], "application/vnd.apple.pkpass")
        page = self.client.get(path, HTTP_USER_AGENT=IPHONE)  # wallets not configured: the home-screen card
        record = WalletPass.objects.get(user=self.player)
        self.assertEqual(page.status_code, 302)
        self.assertTrue(page["Location"].endswith(reverse("wallet:card", args=[record.serial, record.card_key])))
        page = self.client.get(path, HTTP_USER_AGENT="Mozilla/5.0 (Macintosh)")
        self.assertContains(page, "مو مفعّلة")

    def test_logged_in_add_page(self):
        self.assertEqual(self.client.get(reverse("wallet_me:add")).status_code, 302)
        self.client.force_login(self.player)
        with self.configured:
            response = self.client.get(reverse("wallet_me:add"), HTTP_USER_AGENT=IPHONE)
        self.assertEqual(response["Content-Type"], "application/vnd.apple.pkpass")

    def test_scan_code_text_follows_configuration(self):
        self.client.force_login(self.player)
        self.assertContains(self.client.get(reverse("passport", args=["w_player"])), "إضافة إلى الشاشة الرئيسية")
        with self.configured:
            page = self.client.get(reverse("passport", args=["w_player"]))
        self.assertContains(page, "تطلع لك «أضف إلى Apple Wallet»")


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

    def test_scout_has_no_card_page(self):
        scout = User.objects.create_user("w_scout2", "w_scout2@test.local", "pw-123456", role=User.Role.SCOUT)
        record = WalletPass.objects.create(user=scout)
        self.assertEqual(self.client.get(reverse("wallet:card", args=[record.serial, record.card_key])).status_code, 404)
