"""One place to tell a user something: an in-app notification, plus email and SMS when asked for.

Email and SMS go out after the surrounding transaction commits, and never raise.
"""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.utils import timezone

from .models import Notification
from .sms import send_sms

log = logging.getLogger(__name__)


def absolute(url):
    if not url or url.startswith("http"):
        return url
    return settings.SITE_URL.rstrip("/") + url


def send_email(user, subject, lines, url="", action="", *, always=False):
    """A short Arabic RTL email with a plain-text twin. ``lines`` are paragraphs; ``url`` is the button link.

    Skipped while NOTIFY_BY_EMAIL is off, unless ``always`` (account security emails such as password reset).
    """
    if not user or not user.email:
        return False
    if not (always or settings.NOTIFY_BY_EMAIL):
        return False
    context = {
        "name": user.first_name or user.username, "subject": subject, "lines": lines,
        "url": absolute(url), "action": action or "افتح كملنا", "site_url": settings.SITE_URL,
    }
    text = render_to_string("emails/message.txt", context)
    html = render_to_string("emails/message.html", context)
    message = EmailMultiAlternatives(f"كملنا | {subject}", text, settings.DEFAULT_FROM_EMAIL, [user.email])
    message.attach_alternative(html, "text/html")
    try:
        message.send()
        return True
    except Exception:
        log.exception("Email to %s failed", user.email)
        return False


def wants(user, channel):
    """The user's current choice for email or SMS, read fresh: it may have changed since ``user`` was loaded."""
    from accounts.models import Profile

    field = {"email": "notify_email", "sms": "notify_sms"}[channel]
    value = Profile.objects.filter(user_id=user.pk).values_list(field, flat=True).first()
    return value is None or value


def notify(user, kind, title, body="", url="", *, key="", email=None, sms=None):
    """Create an in-app notification for ``user``.

    email: (subject, [lines], action label) to also send an email, if the user wants emails.
    sms:   text to also send by SMS, if the user wants SMS and has a phone number.
    A non-empty ``key`` makes the call idempotent: the same key for the same user is sent once.
    Returns the notification, or None when it was already sent.
    """
    if not user:
        return None
    try:
        with transaction.atomic():
            note = Notification.objects.create(user=user, kind=kind, title=title[:140], body=body[:400], url=url, key=key)
    except IntegrityError:
        return None

    def deliver():
        if email and wants(user, "email"):
            subject, lines, action = (list(email) + [""])[:3]
            send_email(user, subject, lines, url, action)
        if sms and user.phone and wants(user, "sms"):
            send_sms(user.phone, f"كملنا: {sms}")

    if email or sms:
        transaction.on_commit(deliver)
    return note


def mark_read(user, pk=None):
    qs = Notification.objects.filter(user=user).unread()
    if pk is not None:
        qs = qs.filter(pk=pk)
    return qs.update(read_at=timezone.now())
