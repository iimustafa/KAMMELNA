"""Reading a user's notification choices.

Channels per category: ``on`` (the notification is created at all, in the app), ``push`` and ``email``.
Locked categories (account safety, admin work) are always on in the app and as a push, and ignore quiet hours.
A preference can only reduce what a user receives: privacy and consent rules are checked before this.
"""
from django.utils import timezone

from .categories import BY_SLUG, relevant
from .models import NotificationPreference

CHANNELS = ("on", "push", "email")


def get(user):
    prefs = NotificationPreference.objects.filter(user_id=user.pk).first()
    return prefs or NotificationPreference(user=user)


def channel(prefs, slug, name):
    category = BY_SLUG.get(slug)
    if category and category.locked and name in ("on", "push"):
        return True
    value = (prefs.channels or {}).get(slug, {}).get(name)
    return True if value is None else bool(value)


def in_quiet_hours(prefs, now=None):
    if not (prefs.quiet_start and prefs.quiet_end) or prefs.quiet_start == prefs.quiet_end:
        return False
    moment = timezone.localtime(now or timezone.now()).time()
    start, end = prefs.quiet_start, prefs.quiet_end
    return start <= moment < end if start < end else (moment >= start or moment < end)


def decide(user, slug, now=None):
    """Which channels a notification in this category goes to, for this user, right now."""
    if slug not in relevant(user):
        return {"on": False, "push": False, "email": False}
    prefs = get(user)
    on = channel(prefs, slug, "on")
    locked = BY_SLUG[slug].locked
    return {
        "on": on,
        "push": on and channel(prefs, slug, "push") and (locked or not in_quiet_hours(prefs, now)),
        "email": on and channel(prefs, slug, "email"),
        "preview": prefs.push_preview,
    }


def save(user, data):
    """``data``: {slug: {channel: bool}} for the user's relevant categories only, plus the other fields."""
    prefs = get(user)
    allowed = set(relevant(user))
    channels = {}
    for slug, values in data.get("channels", {}).items():
        if slug in allowed and not BY_SLUG[slug].locked:
            channels[slug] = {name: bool(values.get(name)) for name in CHANNELS}
    prefs.channels = channels
    for field in ("quiet_start", "quiet_end", "remind_hours", "push_preview"):
        if field in data:
            setattr(prefs, field, data[field])
    prefs.save()
    return prefs
