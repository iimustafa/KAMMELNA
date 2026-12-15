"""Wallet endpoints.

Player side (login required): every endpoint works on request.user only; no endpoint takes a player id,
so one player can't reach another's card.
Apple web service (called by Wallet itself): authenticated with the pass's own token, per Apple's protocol.
Pictures for Google Wallet: public, addressed by the random membership number (the photo is already public
on the player's passport page).
"""
import hmac
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import http_date, parse_http_date_safe
from django.views.decorators.cache import cache_control
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import apple, data, images, services
from .models import AppleDevice, AppleRegistration, WalletPass

log = logging.getLogger(__name__)


def _back(request):
    return redirect("player:passport")


# ---- player ----

@login_required
@require_GET
def apple_download(request):
    try:
        record, package = services.apple_pass(request.user)
    except services.WalletUnavailable as error:
        messages.error(request, str(error))
        return _back(request)
    return _pkpass_response(record, package)


@login_required
@require_POST
def google_save(request):
    try:
        url = services.google_link(request.user)
    except services.WalletUnavailable as error:
        messages.error(request, str(error))
        return _back(request)
    return redirect(url)


# ---- adding from the phone ----

def _pkpass_response(record, package):
    response = HttpResponse(package, content_type="application/vnd.apple.pkpass")
    response["Content-Disposition"] = f'attachment; filename="kammelna-{record.serial}.pkpass"'
    response["Cache-Control"] = "no-store"
    return response


def _add_for(request, user, via_link):
    """On an iPhone, hand over the pass straight away (Safari opens the "Add to Apple Wallet" sheet); on
    Android, go to Google Wallet. Otherwise, or if that wallet isn't enabled, show the choices."""
    device = services.device_kind(request)
    error = ""
    try:
        if device == "ios" and apple.is_configured():
            record, package = services.apple_pass(user)
            return _pkpass_response(record, package)
        if device == "android" and services.google.is_configured():
            return redirect(services.google_link(user))
    except services.WalletUnavailable as problem:
        error = str(problem)
    if device in ("ios", "android") and not error:
        return redirect(services.card_url(data.membership(user)))  # no wallet for this phone: the home-screen card
    return render(request, "wallet/add.html", {
        "person": user, "device": device, "error": error, "via_link": via_link,
        "card_url": services.card_url(data.membership(user)),
        "apple_on": apple.is_configured(), "google_on": services.google.is_configured(),
    }, status=200)


@require_GET
def add_by_link(request, token):
    """Opened by the phone camera from the QR code on the player's passport page."""
    user = services.user_from_phone_link(token)
    if user is None:
        return render(request, "wallet/add.html", {"expired": True}, status=410)
    if request.GET.get("card") == "apple":
        try:
            record, package = services.apple_pass(user)
        except services.WalletUnavailable as problem:
            return render(request, "wallet/add.html", {"person": user, "error": str(problem), "via_link": True})
        return _pkpass_response(record, package)
    return _add_for(request, user, via_link=True)


@login_required
@require_GET
def add_here(request):
    """The same, for a player who is logged in on the phone (where an expired code sends them)."""
    if not data.eligible(request.user):
        return redirect(request.user.home_url)
    return _add_for(request, request.user, via_link=False)


@login_required
@require_POST
def card_reset(request):
    if not data.eligible(request.user):
        raise Http404
    services.reset_card_key(request.user)
    messages.success(request, "ألغينا رابط بطاقتك القديم. أي بطاقة محفوظة على شاشة جوال بتوقف، وصوّر الرمز الجديد عشان تضيفها من جديد.")
    return redirect("player:passport")


# ---- the home-screen card ----

def _private(response):
    response["Cache-Control"] = "private, no-cache"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "no-referrer"
    return response


@require_GET
def card_page(request, serial, key):
    """The player's card as a full-screen page they add to the iPhone home screen. Anyone without the secret
    link gets 404; the page shows only what the public passport shows."""
    import segno

    record = services.record_from_card(serial, key)
    if record is None:
        raise Http404
    card = data.content(record.user, record)
    return _private(render(request, "wallet/card.html", {
        "card": card, "serial": serial, "key": key,
        "qr": segno.make(card.passport_url, error="m").svg_data_uri(dark="#111018", light="#ffffff", border=2),
        "device": services.device_kind(request),
    }))


@require_GET
def card_manifest(request, serial, key):
    from django.urls import reverse

    record = services.record_from_card(serial, key)
    if record is None:
        raise Http404
    start = reverse("wallet:card", args=[serial, key])
    return _private(JsonResponse({
        "name": "جوازي · كملنا", "short_name": "جوازي", "lang": "ar", "dir": "rtl",
        "start_url": start, "scope": start, "display": "standalone",
        "background_color": "#07060B", "theme_color": "#07060B",
        "icons": [{"src": reverse("wallet:icon", args=[size]), "sizes": f"{size}x{size}", "type": "image/png"} for size in (192, 512)],
    }, content_type="application/manifest+json", json_dumps_params={"ensure_ascii": False}))


@require_GET
@cache_control(public=True, max_age=604800)
def icon(request, size):
    if size not in (180, 192, 512):
        raise Http404
    return HttpResponse(images.app_icon(size), content_type="image/png")


@require_GET
def card_worker(request):
    """Keeps the last card on the phone so it opens without internet (network first, cache as fallback)."""
    script = """
const CACHE = "kammelna-card-v1";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return res;
  }).catch(() => caches.match(e.request)));
});
"""
    response = HttpResponse(script, content_type="application/javascript")
    response["Cache-Control"] = "no-cache"
    return response


# ---- pictures for Google Wallet ----

@require_GET
@cache_control(public=True, max_age=86400)
def picture(request, serial):
    record = get_object_or_404(WalletPass.objects.select_related("user__profile"), serial=serial)
    if not data.eligible(record.user):
        raise Http404
    body = images.player_picture(record.user.profile.avatar or None, record.user.initials, 660)
    return HttpResponse(body, content_type="image/png")


@require_GET
@cache_control(public=True, max_age=604800)
def hero(request):
    return HttpResponse(images.hero_banner(), content_type="image/png")


# ---- Apple Wallet web service (developer.apple.com: "Adding a Web Service to Update Passes") ----

def _authorized_pass(request, pass_type, serial):
    if pass_type != settings.APPLE_WALLET_PASS_TYPE_ID or not settings.APPLE_WALLET_PASS_TYPE_ID:
        return None
    record = WalletPass.objects.select_related("user__profile").filter(serial=serial).first()
    header = request.headers.get("Authorization", "")
    if record is None or not header.startswith("ApplePass "):
        return None
    if not hmac.compare_digest(header[len("ApplePass "):].encode(), record.auth_token.encode()):
        return None
    return record


@csrf_exempt
@require_http_methods(["POST", "DELETE"])
def apple_registration(request, device_id, pass_type, serial):
    record = _authorized_pass(request, pass_type, serial)
    if record is None:
        return HttpResponse(status=401)
    if request.method == "DELETE":
        AppleRegistration.objects.filter(device__library_id=device_id, wallet_pass=record).delete()
        AppleDevice.objects.filter(library_id=device_id, registrations__isnull=True).delete()
        return HttpResponse(status=200)
    try:
        push_token = json.loads(request.body or b"{}").get("pushToken", "")
    except (ValueError, AttributeError):
        push_token = ""
    if not push_token or len(device_id) > 128 or len(push_token) > 256:
        return HttpResponse(status=400)
    device, _ = AppleDevice.objects.update_or_create(library_id=device_id, defaults={"push_token": push_token})
    _, created = AppleRegistration.objects.get_or_create(device=device, wallet_pass=record)
    return HttpResponse(status=201 if created else 200)


@require_GET
def apple_updatable(request, device_id, pass_type):
    """Serial numbers registered on this device that changed since the tag the device last saw."""
    if pass_type != settings.APPLE_WALLET_PASS_TYPE_ID:
        return HttpResponse(status=404)
    records = WalletPass.objects.filter(apple_registrations__device__library_id=device_id)
    since = request.GET.get("passesUpdatedSince", "")
    if since.isdigit():
        records = [r for r in records if int(r.update_tag) > int(since)]
    records = list(records)
    if not records:
        return HttpResponse(status=204)
    return JsonResponse({"serialNumbers": [r.serial for r in records],
                         "lastUpdated": str(max(int(r.update_tag) for r in records))})


@require_GET
def apple_latest(request, pass_type, serial):
    record = _authorized_pass(request, pass_type, serial)
    if record is None:
        return HttpResponse(status=401)
    try:
        package = services.apple_pass_for_device(record)
    except apple.AppleWalletError as error:
        log.error("Apple Wallet update failed for %s: %s", serial, error)
        return HttpResponse(status=503)
    modified = int(record.content_updated_at.timestamp())
    since = parse_http_date_safe(request.headers.get("If-Modified-Since", ""))
    if since is not None and modified <= since:
        return HttpResponse(status=304)
    response = HttpResponse(package, content_type="application/vnd.apple.pkpass")
    response["Last-Modified"] = http_date(modified)
    return response


@csrf_exempt
@require_POST
def apple_log(request):
    try:
        for line in json.loads(request.body or b"{}").get("logs", [])[:20]:
            log.info("Apple Wallet device log: %s", str(line)[:300])
    except (ValueError, AttributeError):
        pass
    return HttpResponse(status=200)
