from datetime import time, timedelta
from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.services import accept_booking, cancel_booking, create_booking, reject_booking
from stadiums.tests import local, make_stadium, make_user

from . import sms
from .models import Notification
from .services import mark_read, notify


@override_settings(SMS_BACKEND="locmem", NOTIFY_BY_EMAIL=True, NOTIFY_BY_SMS=True)
class NotifyTests(TestCase):
    def setUp(self):
        sms.outbox.clear()
        self.user = make_user("ali", phone="551234567")

    def test_key_makes_it_once(self):
        self.assertIsNotNone(notify(self.user, Notification.Kind.MATCH, "مرحبا", key="k1"))
        self.assertIsNone(notify(self.user, Notification.Kind.MATCH, "مرحبا", key="k1"))
        notify(self.user, Notification.Kind.MATCH, "بدون مفتاح")
        notify(self.user, Notification.Kind.MATCH, "بدون مفتاح")
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 3)

    def test_email_and_sms_after_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            notify(self.user, Notification.Kind.BOOKING, "عنوان", url="/me/", email=("الموضوع", ["سطر"], "افتح"), sms="رسالة")
        self.assertEqual(mail.outbox[-1].to, [self.user.email])
        self.assertIn("الموضوع", mail.outbox[-1].subject)
        html = mail.outbox[-1].alternatives[0][0]
        self.assertIn('dir="rtl"', html)
        self.assertIn("/me/", html)
        self.assertEqual(sms.outbox, [{"to": self.user.phone, "body": "كملنا: رسالة"}])

    def test_preferences_respected(self):
        self.user.profile.notify_email = False
        self.user.profile.notify_sms = False
        self.user.profile.save()
        with self.captureOnCommitCallbacks(execute=True):
            notify(self.user, Notification.Kind.BOOKING, "عنوان", email=("س", ["x"]), sms="y")
        self.assertEqual(mail.outbox, [])
        self.assertEqual(sms.outbox, [])
        self.assertTrue(Notification.objects.filter(user=self.user).exists())  # in-app always

    def test_mark_read_and_page(self):
        note = notify(self.user, Notification.Kind.TEAM, "دعوة فريق")
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("player:home")).context["unread_notifications"], 1)
        self.assertContains(self.client.get(reverse("notifications:center")), "دعوة فريق")
        note.refresh_from_db()
        self.assertIsNone(note.read_at)  # viewing the list doesn't mark them read; opening or "mark all" does
        self.assertEqual(mark_read(self.user), 1)
        self.assertEqual(mark_read(self.user), 0)


@override_settings(SMS_BACKEND="locmem", NOTIFY_BY_EMAIL=True, NOTIFY_BY_SMS=True)
class BookingStatusMessageTests(TestCase):
    """Every booking status change reaches the player by email and SMS, in Saudi dialect."""

    def setUp(self):
        sms.outbox.clear()
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player", phone="551112222")
        self.day = timezone.localdate() + timedelta(days=2)

    def book(self, **stadium):
        stadium = make_stadium(self.owner, hours=(time(16), time(23)), price_per_hour=Decimal("200"), **stadium)
        with self.captureOnCommitCallbacks(execute=True):
            return create_booking(player=self.player, stadium=stadium, day=self.day, start=local(self.day, 18), slot_count=1)

    def player_texts(self):
        return [m["body"] for m in sms.outbox if m["to"] == self.player.phone]

    def player_subjects(self):
        return [m.subject for m in mail.outbox if m.to == [self.player.email]]

    def test_confirmed(self):
        booking = self.book()
        self.assertTrue(any("تم تأكيد حجزك" in s for s in self.player_subjects()))
        self.assertIn(booking.reference, self.player_texts()[-1])

    def test_pending_then_accepted(self):
        booking = self.book(requires_approval=True)
        self.assertTrue(any("وصل طلب حجزك" in s for s in self.player_subjects()))
        with self.captureOnCommitCallbacks(execute=True):
            accept_booking(booking, by=self.owner)
        self.assertIn("انقبل حجزك", self.player_subjects()[-1])
        self.assertEqual(len(self.player_texts()), 2)

    def test_rejected(self):
        booking = self.book(requires_approval=True)
        with self.captureOnCommitCallbacks(execute=True):
            reject_booking(booking, by=self.owner, reason="صيانة")
        self.assertIn("ما انقبل", self.player_subjects()[-1])
        self.assertIn("صيانة", self.player_texts()[-1])

    def test_cancelled_by_owner(self):
        booking = self.book()
        with self.captureOnCommitCallbacks(execute=True):
            cancel_booking(booking, by=self.owner, reason="مطر")
        self.assertIn("الملعب ألغى حجزك", self.player_subjects()[-1])
        self.assertIn("مطر", self.player_texts()[-1])

    def test_sms_off_keeps_email(self):
        self.player.profile.notify_sms = False
        self.player.profile.save()
        self.book()
        self.assertEqual(self.player_texts(), [])
        self.assertTrue(self.player_subjects())


@override_settings(SMS_BACKEND="locmem", NOTIFY_BY_EMAIL=False, NOTIFY_BY_SMS=False)
class SwitchedOffTests(TestCase):
    """Until email and SMS are set up, only in-app notifications go out."""

    def setUp(self):
        sms.outbox.clear()
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player", phone="551112222")

    def test_booking_sends_nothing_outside_the_app(self):
        day = timezone.localdate() + timedelta(days=2)
        stadium = make_stadium(self.owner, hours=(time(16), time(23)), price_per_hour=Decimal("200"))
        with self.captureOnCommitCallbacks(execute=True):
            create_booking(player=self.player, stadium=stadium, day=day, start=local(day, 18), slot_count=1)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(sms.outbox, [])
        self.assertTrue(Notification.objects.filter(user=self.player).exists())
        self.assertTrue(Notification.objects.filter(user=self.owner).exists())

    def test_password_reset_still_emails(self):
        self.client.post(reverse("accounts:password_reset"), {"email": self.player.email})
        self.assertEqual(len(mail.outbox), 1)

    def test_settings_page_says_coming_soon(self):
        self.client.force_login(self.player)
        self.assertContains(self.client.get(reverse("player:settings")), "بتتفعّل قريبًا")
