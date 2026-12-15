"""Issuing a player's wallet card and keeping it in step with the platform.

The platform is the source of truth: every card is rebuilt from data.content(). A change is published only
when the content's fingerprint changes, and a failed call to Apple or Google is logged and remembered on the
WalletPass; it never stops the profile save (or anything else) that triggered it.
"""
import logging

from django.utils import timezone

from . import apple, data, google
from .models import WalletPass

log = logging.getLogger(__name__)


class WalletUnavailable(Exception):
    """A short message for the player; technical details go to the log only."""


def _refresh(card_record, content):
    """Store the new fingerprint if the content changed. Returns True when it did."""
    if card_record.fingerprint == content.fingerprint:
        return False
    card_record.fingerprint = content.fingerprint
    card_record.content_updated_at = timezone.now()
    card_record.save(update_fields=["fingerprint", "content_updated_at"])
    return True


def apple_pass(user):
    """Signed .pkpass bytes for the player's own card."""
    if not data.eligible(user):
        raise WalletUnavailable("جواز اللاعب للاعبين فقط.")
    problem = apple.config_problem()
    if problem:
        log.info("Apple Wallet not configured: %s", problem)
        raise WalletUnavailable("Apple Wallet مو مفعّل في كملنا للحين.")
    record = data.membership(user)
    content = data.content(user, record)
    _refresh(record, content)
    try:
        package = apple.build_pkpass(content, record, user.profile.avatar or None)
    except apple.AppleWalletError as error:
        log.error("Apple Wallet pass failed for %s: %s", record.serial, error)
        raise WalletUnavailable("ما قدرنا نجهّز البطاقة لـ Apple Wallet. جرّب بعد شوي.") from error
    record.apple_downloaded_at = timezone.now()
    record.save(update_fields=["apple_downloaded_at"])
    return record, package


def apple_pass_for_device(record):
    """The latest pass, for Apple Wallet's update request (already authenticated by token)."""
    content = data.content(record.user, record)
    _refresh(record, content)
    return apple.build_pkpass(content, record, record.user.profile.avatar or None)


def google_link(user):
    """A signed "Save to Google Wallet" URL for the player's own card. Saving is finished by the player in
    Google Wallet; this only issues the link."""
    if not data.eligible(user):
        raise WalletUnavailable("جواز اللاعب للاعبين فقط.")
    problem = google.config_problem()
    if problem:
        log.info("Google Wallet not configured: %s", problem)
        raise WalletUnavailable("Google Wallet مو مفعّل في كملنا للحين.")
    record = data.membership(user)
    content = data.content(user, record)
    _refresh(record, content)
    via_api = True
    try:
        google.ensure_class()
        google.upsert_object(content)
    except google.GoogleWalletError as error:
        log.warning("Google Wallet API unavailable, using a full save link for %s: %s", record.serial, error)
        via_api = False
    try:
        url = google.save_url(content, created_by_api=via_api)
    except (google.GoogleWalletError, ValueError) as error:
        log.error("Google Wallet link failed for %s: %s", record.serial, type(error).__name__)
        raise WalletUnavailable("ما قدرنا نجهّز رابط Google Wallet. جرّب بعد شوي.") from error
    record.google_link_issued_at = timezone.now()
    record.google_fingerprint = content.fingerprint if via_api else record.google_fingerprint
    record.save(update_fields=["google_link_issued_at", "google_fingerprint"])
    return url


def sync(user):
    """Publish the player's latest card where they hold it. Safe to call often: does nothing unless the
    content changed, and never raises."""
    record = WalletPass.objects.filter(user=user).first()
    if record is None or not data.eligible(user):
        return False
    try:
        content = data.content(user, record)
        changed = _refresh(record, content)
        errors = []
        if changed:
            tokens = list(record.apple_registrations.values_list("device__push_token", flat=True))
            if tokens:
                try:
                    apple.push(tokens)
                except Exception as error:  # noqa: BLE001 — a push must never break the caller
                    errors.append(f"apple: {type(error).__name__}")
        if record.google_link_issued_at and record.google_fingerprint != content.fingerprint and google.is_configured():
            try:
                if google.patch_object(content):
                    record.google_fingerprint = content.fingerprint
            except google.GoogleWalletError as error:
                errors.append(f"google: {error}")
        record.last_sync_error = "; ".join(errors)[:200]
        record.last_synced_at = timezone.now()
        record.save(update_fields=["google_fingerprint", "last_sync_error", "last_synced_at"])
        if errors:
            log.warning("Wallet sync for %s had problems: %s", record.serial, record.last_sync_error)
        return changed
    except Exception:  # noqa: BLE001
        log.exception("Wallet sync failed for user %s", user.pk)
        return False


def sync_all():
    """For the periodic job: catches changes no single save signals (a match ending adds a played game)."""
    changed = 0
    for record in WalletPass.objects.select_related("user", "user__profile"):
        changed += bool(sync(record.user))
    return changed


def panel(user):
    """Everything the "My Digital Player Passport" section shows. Creates the membership number on first view."""
    import segno
    from django.contrib.staticfiles import finders

    if not data.eligible(user):
        return None
    record = data.membership(user)
    content = data.content(user, record)
    return {
        "card": content,
        "record": record,
        "qr": segno.make(content.passport_url, error="m").svg_data_uri(dark="#ffffff", light=None, border=0),
        "apple_on": apple.is_configured(),
        "google_on": google.is_configured(),
        "apple_devices": record.apple_registrations.count(),
        "phone_qr": segno.make(phone_link(user), error="m").svg_data_uri(dark="#ffffff", light=None, border=0),
        "phone_minutes": PHONE_LINK_MINUTES,
        "card_url": card_url(record),
        "auto_updates": bool(apple.web_service_url()),
        # Official "Add to … Wallet" badges, when downloaded from Apple/Google into static/wallet/badges/.
        "apple_badge": "wallet/badges/apple-wallet-ar.svg" if finders.find("wallet/badges/apple-wallet-ar.svg") else "",
        "google_badge": "wallet/badges/google-wallet-ar.svg" if finders.find("wallet/badges/google-wallet-ar.svg") else "",
    }


# ---- adding from the phone by scanning a code on the computer ----

PHONE_LINK_SALT = "wallet.phone-add"
PHONE_LINK_MINUTES = 15


def phone_link(user):
    """A short-lived signed link the player's phone can open to get *their own* card, without logging in on
    the phone. It names the player and their membership number; it expires after PHONE_LINK_MINUTES."""
    from django.core import signing
    from django.urls import reverse

    record = data.membership(user)
    token = signing.dumps({"s": record.serial}, salt=PHONE_LINK_SALT)  # the membership number, never the db id
    return data.absolute(reverse("wallet:add", args=[token]))


def user_from_phone_link(token):
    """The player a phone link belongs to, or None if it's invalid, expired, or the card was replaced."""
    from django.core import signing

    try:
        payload = signing.loads(token, salt=PHONE_LINK_SALT, max_age=PHONE_LINK_MINUTES * 60)
    except signing.BadSignature:  # includes SignatureExpired
        return None
    record = WalletPass.objects.select_related("user__profile").filter(serial=str(payload.get("s", ""))).first()
    if record is None or not data.eligible(record.user):
        return None
    return record.user


def device_kind(request):
    agent = request.headers.get("User-Agent", "")
    if any(name in agent for name in ("iPhone", "iPad", "iPod")):
        return "ios"
    if "Android" in agent:
        return "android"
    return "other"


# ---- the home-screen card (free alternative to the wallets) ----

def card_url(record):
    from django.urls import reverse

    return data.absolute(reverse("wallet:card", args=[record.serial, record.card_key]))


def record_from_card(serial, key):
    import hmac

    record = WalletPass.objects.select_related("user__profile").filter(serial=serial).first()
    if record is None or not data.eligible(record.user) or not hmac.compare_digest(record.card_key.encode(), str(key).encode()):
        return None
    return record


def reset_card_key(user):
    """Retire every saved home-screen card link of this player."""
    from .models import new_token

    record = data.membership(user)
    record.card_key = new_token()
    record.save(update_fields=["card_key"])
    return record
