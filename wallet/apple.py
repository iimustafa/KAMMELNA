"""Apple Wallet: real .pkpass packages (PassKit "generic" pass), signed with the Pass Type ID certificate.

A .pkpass is a zip of pass.json, images, manifest.json (SHA-1 of every file) and ``signature``: a detached
PKCS #7 signature of manifest.json made with the pass certificate, carrying Apple's WWDR intermediate.
Updates use Apple's web service protocol (views.apple_*) and an empty APNs push to each registered device.

Nothing secret is in code: the .p12, its password and the WWDR certificate come from settings/environment.
"""
import hashlib
import io
import json
import logging
import os
import tempfile
import zipfile
from functools import lru_cache

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.serialization import pkcs7, pkcs12
from django.conf import settings

from . import images

log = logging.getLogger(__name__)


class AppleWalletError(Exception):
    """Something the player can't fix: shown as a short message, details go to the log."""


# ---- configuration ----

def config_problem():
    """None when Apple Wallet can sign passes, else what is missing (setting names only, never values)."""
    missing = [name for name in ("APPLE_WALLET_PASS_TYPE_ID", "APPLE_WALLET_TEAM_ID", "APPLE_WALLET_CERT_PATH",
                                 "APPLE_WALLET_WWDR_PATH") if not getattr(settings, name)]
    if missing:
        return "ناقص: " + "، ".join(missing)
    for name in ("APPLE_WALLET_CERT_PATH", "APPLE_WALLET_WWDR_PATH"):
        if not os.path.isfile(getattr(settings, name)):
            return f"الملف في {name} مو موجود"
    return None


def is_configured():
    return config_problem() is None


def web_service_url():
    """HTTPS address Wallet calls for updates, or "" (then the card works but doesn't update itself)."""
    url = settings.APPLE_WALLET_WEB_SERVICE_URL or settings.SITE_URL.rstrip("/") + "/wallet/apple"
    return url if url.startswith("https://") else ""


@lru_cache(maxsize=4)
def _credentials(cert_path, wwdr_path, password, _mtimes):
    with open(cert_path, "rb") as handle:
        key, cert, _ = pkcs12.load_key_and_certificates(handle.read(), password.encode() if password else None)
    if key is None or cert is None:
        raise AppleWalletError("the .p12 has no private key or certificate")
    with open(wwdr_path, "rb") as handle:
        raw = handle.read()
    wwdr = x509.load_pem_x509_certificate(raw) if b"-----BEGIN" in raw else x509.load_der_x509_certificate(raw)
    return key, cert, wwdr


def credentials():
    problem = config_problem()
    if problem:
        raise AppleWalletError(problem)
    paths = (settings.APPLE_WALLET_CERT_PATH, settings.APPLE_WALLET_WWDR_PATH)
    try:
        return _credentials(*paths, settings.APPLE_WALLET_CERT_PASSWORD, tuple(os.path.getmtime(p) for p in paths))
    except (ValueError, TypeError, OSError) as error:  # wrong password, corrupt file
        raise AppleWalletError(f"could not read the signing certificate: {type(error).__name__}") from error


# ---- the pass ----

def _field(key, label, value, change=None):
    field = {"key": key, "label": label, "value": value}
    if change:
        field["changeMessage"] = change
    return field


def pass_json(card, wallet_pass):
    """pass.json for one player. Only fields with real values are included."""
    secondary = [_field("position", "المركز", card.position or "غير محدد", "مركزك صار %@")]
    if card.city:
        secondary.append(_field("city", "المدينة", card.city))
    auxiliary = [
        _field("played", "المباريات", card.played, "صار عندك %@ مباراة"),
        _field("mvp", "أفضل لاعب", card.mvp, "صار عندك %@ جائزة أفضل لاعب"),
    ]
    if card.rating is not None:
        auxiliary.append(_field("rating", "التقييم", f"{card.rating:.1f}", "تقييمك صار %@"))
    data = {
        "formatVersion": 1,
        "passTypeIdentifier": settings.APPLE_WALLET_PASS_TYPE_ID,
        "teamIdentifier": settings.APPLE_WALLET_TEAM_ID,
        "serialNumber": card.serial,
        "organizationName": "KAMMELNA",
        "description": "جواز لاعب كملنا",
        "logoText": "KAMMELNA",
        "backgroundColor": "rgb(17, 16, 24)",
        "foregroundColor": "rgb(255, 255, 255)",
        "labelColor": "rgb(25, 242, 180)",
        "sharingProhibited": True,
        "generic": {
            "headerFields": [_field("sport", "الرياضة", card.sport)],
            "primaryFields": [_field("name", "اللاعب", card.name, "اسمك صار %@")],
            "secondaryFields": secondary,
            "auxiliaryFields": auxiliary,
            "backFields": [
                _field("membership", "رقم العضوية", card.serial),
                _field("since", "عضو من", card.member_since),
                _field("ratings", "عدد التقييمات", card.ratings_count),
                _field("passport", "جواز اللاعب", card.passport_url),
                _field("about", "عن البطاقة",
                       "بطاقة عضويتك في كملنا. الأرقام محسوبة من مبارياتك وحجوزاتك المسجلة، وتتحدث تلقائياً."),
            ],
        },
        "barcodes": [{"format": "PKBarcodeFormatQR", "message": card.passport_url,
                      "messageEncoding": "iso-8859-1", "altText": card.serial}],
    }
    url = web_service_url()
    if url:
        data["webServiceURL"] = url
        data["authenticationToken"] = wallet_pass.auth_token
    return data


def pass_files(card, wallet_pass, avatar_file):
    files = {"pass.json": json.dumps(pass_json(card, wallet_pass), ensure_ascii=False, indent=1).encode()}
    for suffix, scale in (("", 1), ("@2x", 2), ("@3x", 3)):
        files[f"icon{suffix}.png"] = images.brand_mark(29 * scale)
        files[f"logo{suffix}.png"] = images.brand_mark(50 * scale)
        files[f"thumbnail{suffix}.png"] = images.player_picture(avatar_file, card.initials, 90 * scale)
    return files


def manifest(files):
    return json.dumps({name: hashlib.sha1(body).hexdigest() for name, body in sorted(files.items())}, indent=1).encode()


def sign(manifest_bytes):
    key, cert, wwdr = credentials()
    try:
        return (pkcs7.PKCS7SignatureBuilder().set_data(manifest_bytes)
                .add_signer(cert, key, hashes.SHA256()).add_certificate(wwdr)
                .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary]))
    except (ValueError, TypeError) as error:
        raise AppleWalletError(f"signing failed: {type(error).__name__}") from error


def build_pkpass(card, wallet_pass, avatar_file):
    """The signed .pkpass bytes."""
    files = pass_files(card, wallet_pass, avatar_file)
    files["manifest.json"] = manifest(files)
    files["signature"] = sign(files["manifest.json"])
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as package:
        for name, body in files.items():
            package.writestr(name, body)
    return out.getvalue()


# ---- update pushes ----

def push(tokens):
    """Tell devices a pass changed: an empty APNs push signed with the pass certificate (HTTP/2).
    Returns how many were accepted. Needs the optional ``h2`` package; without it, devices still get the
    new card when the player refreshes it in Wallet."""
    if not tokens or not is_configured():
        return 0
    try:
        import httpx
        import h2  # noqa: F401  (httpx's HTTP/2 support)
    except ImportError:
        log.warning("Apple Wallet push skipped: install h2 (pip install h2) to send update pushes")
        return 0
    key, cert, _ = credentials()
    sent = 0
    with tempfile.TemporaryDirectory() as folder:
        pem = os.path.join(folder, "pass.pem")
        with open(os.open(pem, os.O_WRONLY | os.O_CREAT, 0o600), "wb") as handle:
            handle.write(cert.public_bytes(serialization.Encoding.PEM))
            handle.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        with httpx.Client(http2=True, cert=pem, timeout=settings.WALLET_TIMEOUT) as client:
            for token in tokens:
                try:
                    response = client.post(f"{settings.APPLE_WALLET_APNS_HOST}/3/device/{token}", content=b"{}",
                                           headers={"apns-topic": settings.APPLE_WALLET_PASS_TYPE_ID})
                    if response.status_code == 200:
                        sent += 1
                    else:
                        log.warning("APNs refused a wallet push: %s", response.status_code)
                except httpx.HTTPError as error:
                    log.warning("APNs push failed: %s", type(error).__name__)
    return sent
