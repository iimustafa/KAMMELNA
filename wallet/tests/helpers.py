"""Throwaway signing material for tests: a fake "WWDR" CA, a pass certificate it issued (in a .p12 with a
password), and a Google service-account key file. Nothing here is a real Apple or Google credential."""
import datetime
import json
import os
import shutil
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from django.core.cache import cache
from django.test import TestCase, override_settings

from accounts.models import User

PASS_TYPE = "pass.test.kammelna"
P12_PASSWORD = "test-only-password"


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(subject, issuer, public_key, signing_key, ca):
    now = datetime.datetime.now(datetime.timezone.utc)
    return (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(public_key)
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
            .sign(signing_key, hashes.SHA256()))


def make_material(folder):
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca = _cert(_name("Test WWDR"), _name("Test WWDR"), ca_key.public_key(), ca_key, True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cert = _cert(_name(f"Pass Type ID: {PASS_TYPE}"), ca.subject, key.public_key(), ca_key, False)
    paths = {"p12": os.path.join(folder, "pass.p12"), "wwdr": os.path.join(folder, "wwdr.pem"),
             "google": os.path.join(folder, "google.json")}
    with open(paths["p12"], "wb") as handle:
        handle.write(pkcs12.serialize_key_and_certificates(
            b"pass", key, cert, None, serialization.BestAvailableEncryption(P12_PASSWORD.encode())))
    with open(paths["wwdr"], "wb") as handle:
        handle.write(ca.public_bytes(serialization.Encoding.PEM))
    gkey = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with open(paths["google"], "w") as handle:
        json.dump({"type": "service_account", "client_email": "wallet@test.iam.gserviceaccount.com",
                   "private_key": gkey.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                     serialization.NoEncryption()).decode()}, handle)
    paths["google_public"] = gkey.public_key()
    return paths


class WalletCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.folder = tempfile.mkdtemp()
        cls.material = make_material(cls.folder)
        cls.configured = override_settings(
            APPLE_WALLET_PASS_TYPE_ID=PASS_TYPE, APPLE_WALLET_TEAM_ID="TEAM123456",
            APPLE_WALLET_CERT_PATH=cls.material["p12"], APPLE_WALLET_CERT_PASSWORD=P12_PASSWORD,
            APPLE_WALLET_WWDR_PATH=cls.material["wwdr"], APPLE_WALLET_WEB_SERVICE_URL="https://kammelna.test/wallet/apple",
            GOOGLE_WALLET_ISSUER_ID="3388000000000000000", GOOGLE_WALLET_SERVICE_ACCOUNT_FILE=cls.material["google"],
            GOOGLE_WALLET_ORIGINS=["https://kammelna.test"], SITE_URL="https://kammelna.test",
        )

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        cache.clear()
        self.player = User.objects.create_user("w_player", "w_player@test.local", "pw-123456", first_name="سالم", last_name="الحربي")
        self.player.profile.position = "mid"
        self.player.profile.city = "الرياض"
        self.player.profile.save()
        self.other = User.objects.create_user("w_other", "w_other@test.local", "pw-123456", first_name="ناصر")
