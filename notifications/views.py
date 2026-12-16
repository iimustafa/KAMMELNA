"""Notification center, preferences, push devices, and the installable app (manifest, service worker).

Every endpoint works on request.user's own notifications and devices only.
"""
import json
from datetime import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST

from . import preferences, push
from .categories import BY_SLUG, for_user
from .models import NotificationPreference, PushSubscription
from .services import mark_read, safe_url


def _layout(user):
    return "owner/base.html" if user.is_stadium_owner else "player/base.html"


def _throttled(user, bucket, limit, seconds):
    key = f"notify:{bucket}:{user.pk}"
    if cache.add(key, 1, timeout=seconds):
        return False
    try:
        return cache.incr(key) > limit
    except ValueError:
        cache.set(key, 1, timeout=seconds)
        return False


def _back(request):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}) and target.startswith("/"):
        return redirect(target)
    return redirect("notifications:center")


# ---- notification center ----

@login_required
@require_GET
def center(request):
    user = request.user
    categories = for_user(user)
    chosen = BY_SLUG.get(request.GET.get("c", "")) if request.GET.get("c") in {c.slug for c in categories} else None
    unread_only = request.GET.get("s") == "unread"
    items = user.notifications.all()
    if chosen:
        items = items.filter(kind__in=chosen.kinds)
    if unread_only:
        items = items.unread()
    page = Paginator(items, 20).get_page(request.GET.get("page"))
    unread_by_kind = dict(user.notifications.unread().values_list("kind").annotate(n=Count("pk")).values_list("kind", "n"))
    tabs = [{"category": c, "unread": sum(unread_by_kind.get(k, 0) for k in c.kinds)} for c in categories]
    used = set(user.notifications.values_list("kind", flat=True).distinct())
    tabs = [t for t in tabs if set(t["category"].kinds) & used or t["category"] == chosen]
    query = "&".join(part for part in (f"c={chosen.slug}" if chosen else "", "s=unread" if unread_only else "") if part)
    return render(request, "notifications/center.html", {
        "layout": _layout(user), "section": "notifications", "page": page, "tabs": tabs, "chosen": chosen,
        "unread_only": unread_only, "query": query, "unread_total": sum(unread_by_kind.values()),
        "here": request.get_full_path(),
    })


@login_required
@require_POST
def open_note(request, pk):
    note = get_object_or_404(request.user.notifications, pk=pk)
    mark_read(request.user, pk)
    return redirect(safe_url(note.url) or "notifications:center")


@login_required
@require_POST
def read_note(request, pk):
    get_object_or_404(request.user.notifications, pk=pk)
    mark_read(request.user, pk)
    return _back(request)


@login_required
@require_POST
def read_all(request):
    category = BY_SLUG.get(request.POST.get("c", ""))
    mark_read(request.user, kinds=category.kinds if category else None)
    return _back(request)


@login_required
@require_POST
def dismiss(request, pk):
    get_object_or_404(request.user.notifications, pk=pk).delete()
    return _back(request)


# ---- preferences ----

def _time(value):
    try:
        hour, minute = (int(part) for part in (value or "").split(":")[:2])
        return time(hour, minute)
    except (TypeError, ValueError):
        return None


@login_required
def preferences_view(request):
    user = request.user
    prefs = preferences.get(user)
    categories = for_user(user)
    email_on = settings.NOTIFY_BY_EMAIL
    if request.method == "POST":
        data = {"channels": {}}
        for category in categories:
            data["channels"][category.slug] = {
                "on": f"{category.slug}-on" in request.POST,
                "push": f"{category.slug}-push" in request.POST,
                "email": f"{category.slug}-email" in request.POST if email_on else preferences.channel(prefs, category.slug, "email"),
            }
        data["quiet_start"] = _time(request.POST.get("quiet_start")) if request.POST.get("quiet") else None
        data["quiet_end"] = _time(request.POST.get("quiet_end")) if request.POST.get("quiet") else None
        hours = request.POST.get("remind_hours", "")
        if hours.isdigit() and int(hours) in dict(NotificationPreference.REMIND_CHOICES):
            data["remind_hours"] = int(hours)
        data["push_preview"] = "push_preview" in request.POST
        preferences.save(user, data)
        messages.success(request, "تمام، انحفظت تفضيلات الإشعارات.")
        return redirect("notifications:preferences")
    rows = [{
        "category": c,
        "on": preferences.channel(prefs, c.slug, "on"),
        "push": preferences.channel(prefs, c.slug, "push"),
        "email": preferences.channel(prefs, c.slug, "email"),
    } for c in categories]
    return render(request, "notifications/preferences.html", {
        "layout": _layout(user), "section": "notifications", "rows": rows, "prefs": prefs, "email_on": email_on,
        "remind_choices": NotificationPreference.REMIND_CHOICES, "plays": "reminders" in {c.slug for c in categories},
        "devices": user.push_subscriptions.all(), "push_on": push.is_configured(),
        "vapid_key": settings.WEBPUSH_VAPID_PUBLIC_KEY.strip() if push.is_configured() else "",
    })


# ---- push devices ----

def device_label(agent):
    agent = agent or ""
    for needle, label in (("iPhone", "آيفون"), ("iPad", "آيباد"), ("Android", "أندرويد"), ("Macintosh", "ماك"), ("Windows", "ويندوز")):
        if needle in agent:
            return label
    return "متصفح"


def _json(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


@login_required
@require_POST
def push_subscribe(request):
    if not push.is_configured():
        return JsonResponse({"ok": False, "error": "التنبيهات مو مفعّلة في كملنا للحين."}, status=503)
    if _throttled(request.user, "subscribe", 20, 3600):
        return JsonResponse({"ok": False, "error": "محاولات كثيرة. جرّب بعد شوي."}, status=429)
    body = _json(request)
    endpoint = str(body.get("endpoint", ""))[:600]
    keys = body.get("keys") or {}
    p256dh, auth = str(keys.get("p256dh", ""))[:120], str(keys.get("auth", ""))[:40]
    if not push.endpoint_allowed(endpoint) or not push.valid_keys(p256dh, auth):
        return JsonResponse({"ok": False, "error": "الاشتراك مو صالح."}, status=400)
    subscription, _ = PushSubscription.objects.update_or_create(endpoint=endpoint, defaults={
        "user": request.user, "p256dh": p256dh, "auth": auth, "failures": 0,
        "label": device_label(request.headers.get("User-Agent")),
    })
    extra = request.user.push_subscriptions.order_by("-created_at").values_list("pk", flat=True)[settings.WEBPUSH_MAX_DEVICES:]
    PushSubscription.objects.filter(pk__in=list(extra)).delete()
    return JsonResponse({"ok": True, "id": subscription.pk, "label": subscription.label})


@login_required
@require_POST
def push_unsubscribe(request):
    """Remove one of the user's devices: by endpoint (from the browser) or by id (from the device list)."""
    body = _json(request) if request.content_type == "application/json" else request.POST
    devices = request.user.push_subscriptions.all()
    if body.get("endpoint"):
        devices = devices.filter(endpoint=str(body["endpoint"])[:600])
    elif str(body.get("id", "")).isdigit():
        devices = devices.filter(pk=int(body["id"]))
    else:
        devices = devices.none()
    removed = devices.delete()[0]
    if request.content_type == "application/json":
        return JsonResponse({"ok": True, "removed": removed})
    messages.success(request, "شلنا الجهاز، وما بيوصله تنبيهات.")
    return redirect("notifications:preferences")


@login_required
@require_POST
def push_test(request):
    if not push.is_configured():
        return JsonResponse({"ok": False, "error": "التنبيهات مو مفعّلة في كملنا للحين."}, status=503)
    if _throttled(request.user, "test", 5, 600):
        return JsonResponse({"ok": False, "error": "جرّبت كثير. انتظر دقائق."}, status=429)
    results = push.send_to_user(request.user.pk, {
        "title": "تنبيه تجريبي من كملنا", "body": "إذا شفت هذا، التنبيهات شغالة على هالجهاز.",
        "url": reverse("notifications:preferences"), "tag": "test", "category": "platform",
    }, ttl=600)
    sent = sum(1 for r in results.values() if r == "sent")
    return JsonResponse({"ok": sent > 0, "sent": sent, "devices": len(results)})


# ---- installable app ----

@require_GET
@cache_control(public=True, max_age=3600)
def manifest(request):
    return JsonResponse({
        "name": "كملنا", "short_name": "كملنا", "lang": "ar", "dir": "rtl",
        "description": "ناقصكم لاعب؟ كملنا. مباريات وملاعب وبطولات في مكان واحد.",
        "id": "/", "start_url": "/?source=app", "scope": "/", "display": "standalone",
        "background_color": "#07060B", "theme_color": "#07060B",
        "icons": [
            {"src": reverse("wallet:icon", args=[192]), "sizes": "192x192", "type": "image/png"},
            {"src": reverse("wallet:icon", args=[512]), "sizes": "512x512", "type": "image/png"},
            {"src": reverse("wallet:icon", args=[512]), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }, content_type="application/manifest+json", json_dumps_params={"ensure_ascii": False})


@require_GET
def service_worker(request):
    response = render(request, "notifications/sw.js", {"version": settings.PWA_VERSION}, content_type="application/javascript")
    response["Cache-Control"] = "no-cache"
    response["Service-Worker-Allowed"] = "/"
    return response


@require_GET
def offline(request):
    return render(request, "notifications/offline.html")
