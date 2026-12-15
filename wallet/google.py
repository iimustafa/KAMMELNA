"""Google Wallet: a Generic pass class for KAMMELNA and one Generic object per player.

Objects are created/updated with the Wallet REST API using a service account (OAuth 2 JWT bearer flow), and
the player saves theirs through a signed "Save to Google Wallet" link (JWT, RS256). If the API can't be
reached, the link carries the whole class and object, which Google creates when the player saves.

The service account key stays on the server: it is read from a file whose path is in settings.
"""
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache

import jwt
from django.core.cache import cache
from django.conf import settings
from django.urls import reverse

from .data import absolute

log = logging.getLogger(__name__)

API = "https://walletobjects.googleapis.com/walletobjects/v1"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/wallet_object.issuer"
SAVE_URL = "https://pay.google.com/gp/v/save/"


class GoogleWalletError(Exception):
    pass


# ---- configuration ----

def config_problem():
    missing = [n for n in ("GOOGLE_WALLET_ISSUER_ID", "GOOGLE_WALLET_SERVICE_ACCOUNT_FILE") if not getattr(settings, n)]
    if missing:
        return "ناقص: " + "، ".join(missing)
    if not os.path.isfile(settings.GOOGLE_WALLET_SERVICE_ACCOUNT_FILE):
        return "ملف حساب الخدمة مو موجود"
    try:
        account = service_account()
    except GoogleWalletError as error:
        return str(error)
    if not account.get("client_email") or not account.get("private_key"):
        return "ملف حساب الخدمة ناقص (client_email أو private_key)"
    return None


def is_configured():
    return config_problem() is None


@lru_cache(maxsize=2)
def _load_account(path, _mtime):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def service_account():
    path = settings.GOOGLE_WALLET_SERVICE_ACCOUNT_FILE
    try:
        return _load_account(path, os.path.getmtime(path))
    except (OSError, ValueError) as error:
        raise GoogleWalletError("ملف حساب الخدمة ما ينقرأ") from error


def class_id():
    return f"{settings.GOOGLE_WALLET_ISSUER_ID}.{settings.GOOGLE_WALLET_CLASS_SUFFIX}"


def object_id(serial):
    return f"{settings.GOOGLE_WALLET_ISSUER_ID}.{re.sub(r'[^A-Za-z0-9._-]', '_', serial)}"


# ---- pass content ----

def _text(value):
    return {"defaultValue": {"language": "ar", "value": str(value)}}


def _row(*ids):
    items = [{"firstValue": {"fields": [{"fieldPath": f"object.textModulesData['{i}']"}]}} for i in ids]
    if len(items) == 3:
        return {"threeItems": {"startItem": items[0], "middleItem": items[1], "endItem": items[2]}}
    return {"twoItems": {"startItem": items[0], "endItem": items[1]}}


def generic_class():
    return {
        "id": class_id(),
        "classTemplateInfo": {"cardTemplateOverride": {"cardRowTemplateInfos": [
            _row("played", "mvp", "rating"), _row("position", "city"),
        ]}},
    }


def generic_object(card):
    picture_version = card.fingerprint[:12]
    modules = [
        {"id": "played", "header": "المباريات", "body": str(card.played)},
        {"id": "mvp", "header": "أفضل لاعب", "body": str(card.mvp)},
        {"id": "position", "header": "المركز", "body": card.position or "غير محدد"},
        {"id": "sport", "header": "الرياضة", "body": card.sport},
        {"id": "membership", "header": "رقم العضوية", "body": card.serial},
        {"id": "since", "header": "عضو من", "body": card.member_since},
    ]
    if card.rating is not None:  # no ratings yet: left off, not shown as 0
        modules.insert(2, {"id": "rating", "header": "التقييم", "body": f"{card.rating:.1f}"})
    if card.city:
        modules.insert(4, {"id": "city", "header": "المدينة", "body": card.city})
    return {
        "id": object_id(card.serial),
        "classId": class_id(),
        "state": "ACTIVE",
        "hexBackgroundColor": "#111018",
        "cardTitle": _text("كملنا · جواز اللاعب"),
        "subheader": _text(card.position or "لاعب"),
        "header": _text(card.name),
        "logo": {"sourceUri": {"uri": absolute(reverse("wallet:picture", args=[card.serial])) + f"?v={picture_version}"},
                 "contentDescription": _text(f"صورة {card.name}")},
        "heroImage": {"sourceUri": {"uri": absolute(reverse("wallet:hero"))}, "contentDescription": _text("كملنا")},
        "barcode": {"type": "QR_CODE", "value": card.passport_url, "alternateText": card.serial},
        "textModulesData": modules,
        "linksModuleData": {"uris": [{"id": "passport", "uri": card.passport_url, "description": "جواز اللاعب في كملنا"}]},
    }


# ---- REST API ----

def _access_token():
    token = cache.get("wallet:google:token")
    if token:
        return token
    account = service_account()
    now = int(time.time())
    assertion = jwt.encode({"iss": account["client_email"], "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + 3600},
                           account["private_key"], algorithm="RS256")
    body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}).encode()
    status, data = _http("POST", TOKEN_URL, body, {"Content-Type": "application/x-www-form-urlencoded"})
    if status != 200 or "access_token" not in data:
        raise GoogleWalletError(f"token request failed ({status})")
    cache.set("wallet:google:token", data["access_token"], max(60, int(data.get("expires_in", 3600)) - 300))
    return data["access_token"]


def _http(method, url, body=None, headers=None):
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=settings.WALLET_TIMEOUT) as response:  # noqa: S310 — fixed Google URLs
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        return error.code, {}
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        raise GoogleWalletError(f"Google Wallet unreachable: {type(error).__name__}") from error


def api(method, path, payload=None):
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    return _http(method, f"{API}/{path}", body, {"Authorization": f"Bearer {_access_token()}", "Content-Type": "application/json"})


def ensure_class(update=False):
    """Create the KAMMELNA class if Google doesn't have it (or replace it with update=True)."""
    status, _ = api("GET", f"genericClass/{class_id()}")
    if status == 404:
        status, _ = api("POST", "genericClass", generic_class())
    elif status == 200 and update:
        status, _ = api("PUT", f"genericClass/{class_id()}", generic_class())
    if status not in (200, 409):
        raise GoogleWalletError(f"class request failed ({status})")


def upsert_object(card):
    """Create the player's object, or update it if it exists."""
    payload = generic_object(card)
    status, _ = api("POST", "genericObject", payload)
    if status == 409:
        status, _ = api("PUT", f"genericObject/{payload['id']}", payload)
    if status != 200:
        raise GoogleWalletError(f"object request failed ({status})")


def patch_object(card):
    status, _ = api("PATCH", f"genericObject/{object_id(card.serial)}", generic_object(card))
    if status == 404:
        return False  # never saved by the player: nothing to update
    if status != 200:
        raise GoogleWalletError(f"object update failed ({status})")
    return True


# ---- save link ----

def save_url(card, created_by_api=True):
    """Signed "Save to Google Wallet" link. When the API already holds the object, the link only names it;
    otherwise it carries the class and the full object for Google to create on save."""
    account = service_account()
    if created_by_api:
        payload = {"genericObjects": [{"id": object_id(card.serial), "classId": class_id()}]}
    else:
        payload = {"genericClasses": [generic_class()], "genericObjects": [generic_object(card)]}
    claims = {"iss": account["client_email"], "aud": "google", "typ": "savetowallet", "iat": int(time.time()),
              "origins": list(settings.GOOGLE_WALLET_ORIGINS), "payload": payload}
    return SAVE_URL + jwt.encode(claims, account["private_key"], algorithm="RS256")
