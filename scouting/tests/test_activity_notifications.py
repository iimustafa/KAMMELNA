from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from bookings.services import accept_booking, cancel_booking, reject_booking
from matches.services import join_match, leave_match, open_match, organizer_cancel
from notifications.models import Notification
from scouting import alerts, services
from scouting.models import ActivityAlert, ScoutProfile

from .helpers import ScoutCase, make_player, make_scout, open_all


class ActivityAlertTests(ScoutCase):
    def setUp(self):
        super().setUp()
        services.add_player(self.scout, self.watchlist, self.player)

    def scout_notes(self, scout=None):
        return Notification.objects.filter(user=scout or self.scout, kind="scout")

    def test_confirmed_booking_alerts_with_venue(self):
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book()
        note = self.scout_notes().get()
        self.assertIn("حجز حصة تمرين", note.title)
        self.assertIn("ملعب الكشافة", note.body)
        self.assertTrue(ActivityAlert.objects.filter(kind="session", object_id=booking.pk, event="new").exists())

    def test_venue_left_out_without_consent(self):
        open_all(self.player, share_venue=False)
        with self.captureOnCommitCallbacks(execute=True):
            self.book()
        body = self.scout_notes().get().body
        self.assertNotIn("ملعب الكشافة", body)
        self.assertIn("المكان ما شاركه اللاعب", body)

    def test_pending_booking_waits_for_owner(self):
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book(approval=True)
        self.assertFalse(self.scout_notes().exists())
        with self.captureOnCommitCallbacks(execute=True):
            accept_booking(booking, by=self.owner)
        self.assertEqual(self.scout_notes().count(), 1)

    def test_rejected_booking_never_alerts(self):
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book(approval=True)
            reject_booking(booking, by=self.owner)
        self.assertFalse(self.scout_notes().exists())

    def test_failed_transaction_sends_nothing(self):
        from django.db import transaction

        try:
            with self.captureOnCommitCallbacks(execute=True):
                with transaction.atomic():
                    self.book()
                    raise RuntimeError("rollback")
        except RuntimeError:
            pass
        self.assertFalse(self.scout_notes().exists())

    def test_cancellation_only_to_those_told(self):
        late = make_scout("late", verified=True)
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book()
        services.add_player(late, ScoutProfile.objects.get(user=late).user.watchlists.first(), self.player)
        with self.captureOnCommitCallbacks(execute=True):
            cancel_booking(booking, by=self.player)
        self.assertTrue(self.scout_notes().filter(title__contains="انلغت").exists())
        self.assertFalse(self.scout_notes(late).exists())

    def test_match_join_and_leave(self):
        organizer = make_player("org")
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book(player=organizer, hour=20)
            match = open_match(booking=booking, by=organizer, title="مباراة الخميس", capacity=10)
            join_match(match, self.player)
        note = self.scout_notes().get()
        self.assertIn("انضم لمباراة", note.title)
        self.assertIn("مباراة الخميس", note.body)
        with self.captureOnCommitCallbacks(execute=True):
            leave_match(match, self.player)
        self.assertTrue(self.scout_notes().filter(title__contains="انلغت المباراة").exists())

    def test_match_cancelled_by_organizer(self):
        organizer = make_player("org2")
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book(player=organizer, hour=20)
            match = open_match(booking=booking, by=organizer, capacity=10)
            join_match(match, self.player)
        with self.captureOnCommitCallbacks(execute=True):
            organizer_cancel(match, by=organizer, reason="مطر")
        self.assertEqual(self.scout_notes().filter(title__contains="انلغت").count(), 1)

    def test_no_duplicates(self):
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book()
        for _ in range(3):
            alerts.activity_started(ActivityAlert.Kind.SESSION, booking, self.player)
        self.assertEqual(self.scout_notes().count(), 1)

    def test_no_alert_without_consent_or_after_revoking(self):
        open_all(self.player, share_sessions=False)
        with self.captureOnCommitCallbacks(execute=True):
            self.book(days=2)
        self.assertFalse(self.scout_notes().exists())
        open_all(self.player)
        services.save_privacy(self.player, {"discoverable": False})
        with self.captureOnCommitCallbacks(execute=True):
            self.book(days=3)
        self.assertFalse(self.scout_notes().exists())

    def test_scout_preference_off(self):
        ScoutProfile.objects.filter(user=self.scout).update(notify_activities=False)
        with self.captureOnCommitCallbacks(execute=True):
            self.book()
        self.assertFalse(self.scout_notes().exists())

    def test_removed_from_watchlist_or_alerts_off(self):
        entry = self.watchlist.entries.get()
        services.update_entry(self.scout, entry, notify_on=False)
        with self.captureOnCommitCallbacks(execute=True):
            self.book(days=2)
        self.assertFalse(self.scout_notes().exists())
        services.remove_entry(self.scout, entry)
        with self.captureOnCommitCallbacks(execute=True):
            self.book(days=3)
        self.assertFalse(self.scout_notes().exists())

    def test_blocked_scout_gets_nothing(self):
        services.block(self.player, self.scout)
        with self.captureOnCommitCallbacks(execute=True):
            self.book()
        self.assertFalse(self.scout_notes().exists())

    def test_alert_failure_never_breaks_booking(self):
        with mock.patch("scouting.alerts.notify", side_effect=RuntimeError("down")):
            with self.captureOnCommitCallbacks(execute=True):
                booking = self.book()
        self.assertEqual(booking.status, "confirmed")

    @override_settings(SCOUT_REMINDER_HOURS=[24, 3])
    def test_reminders_once_and_nearest_only(self):
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book(days=2)
        ActivityAlert.objects.filter(event="new").update(created_at=timezone.now() - timedelta(days=3))
        start = booking.start
        self.assertEqual(alerts.send_reminders(now=start - timedelta(hours=30)), 0)  # too early
        self.assertEqual(alerts.send_reminders(now=start - timedelta(hours=20)), 1)
        self.assertEqual(alerts.send_reminders(now=start - timedelta(hours=19)), 0)  # already sent
        self.assertEqual(alerts.send_reminders(now=start - timedelta(hours=2)), 1)  # the 3-hour one
        self.assertEqual(ActivityAlert.objects.filter(event="reminder").count(), 2)

    @override_settings(SCOUT_REMINDER_HOURS=[24, 3])
    def test_no_reminder_after_cancel_or_revoke(self):
        with self.captureOnCommitCallbacks(execute=True):
            booking = self.book(days=2)
        ActivityAlert.objects.update(created_at=timezone.now() - timedelta(days=3))
        open_all(self.player, share_sessions=False)
        self.assertEqual(alerts.send_reminders(now=booking.start - timedelta(hours=2)), 0)

    def test_sms_only_when_scout_asks(self):
        with mock.patch("notifications.services.send_sms") as sms, override_settings(NOTIFY_BY_SMS=True):
            self.scout.phone = "0551234567"
            self.scout.save()
            with self.captureOnCommitCallbacks(execute=True):
                self.book(days=2)
            self.assertFalse(sms.called)
