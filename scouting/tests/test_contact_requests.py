from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification
from scouting import policy, services
from scouting.models import ScoutAuditLog, ScoutRequest

from .helpers import ScoutCase, make_player, make_scout, open_all


class ContactTests(ScoutCase):
    def send(self, kind="contact", **extra):
        data = {"message": "شفتك تلعب، نبي نتواصل", "scout_contact": "scout@club.sa", **extra}
        return services.send_request(self.scout, self.player, kind, **data)

    def test_notification_carries_message_and_how_to_reach_the_scout(self):
        request = self.send(reason="تجربة في الأكاديمية", organization="أكاديمية النخبة")
        note = Notification.objects.get(user=self.player, kind="scout")
        details = dict(note.details)
        self.assertEqual(details["الرسالة"], "شفتك تلعب، نبي نتواصل")
        self.assertEqual(details["طريقة التواصل مع الكشّاف"], "scout@club.sa")
        self.assertEqual((details["سبب التواصل"], details["الجهة"]), ("تجربة في الأكاديمية", "أكاديمية النخبة"))
        self.assertEqual(note.body, "أكاديمية النخبة")
        self.assertNotIn("موثّق", note.title + note.body + str(note.data))
        self.assertNotIn("✔", note.title)
        text = str(note.data)
        for private in (self.player.email, str(self.player.phone)):
            self.assertNotIn(private, text)  # nothing about the player goes in it
        self.client.force_login(self.player)
        page = self.client.get(reverse("notifications:center"))
        self.assertContains(page, "طريقة التواصل مع الكشّاف")
        self.assertContains(page, "scout@club.sa")
        services.respond(self.player, request, accept=True)
        answer = Notification.objects.get(user=self.scout, kind="scout")
        self.assertEqual(dict(answer.details)["طريقة التواصل اللي كتبتها"], "scout@club.sa")

    def test_trial_notification_has_time_and_place(self):
        self.send("trial", trial_type="academy", title="يوم مواهب", venue="ملعب الأكاديمية",
                  proposed_at=timezone.now() + timedelta(days=3), instructions="جيب حذاء ملاعب")
        details = dict(Notification.objects.get(user=self.player, kind="scout").details)
        self.assertEqual((details["الفرصة"], details["المكان"], details["تعليمات إضافية"]),
                         ("يوم مواهب", "ملعب الأكاديمية", "جيب حذاء ملاعب"))
        self.assertIn("الموعد المقترح", details)

    def test_contact_flow(self):
        self.client.force_login(self.scout)
        self.client.post(reverse("scouting:contact", args=["p1"]), {"message": "هلا", "scout_contact": "x@y.sa", "organization": "نادي"})
        request = ScoutRequest.objects.get()
        self.assertEqual(request.kind, "contact")
        self.assertTrue(Notification.objects.filter(user=self.player, kind="scout").exists())
        self.client.force_login(self.player)
        inbox = self.client.get(reverse("scouts_me:inbox"))
        self.assertContains(inbox, "هلا")
        self.assertNotContains(inbox, "x@y.sa")  # the scout's contact shows only after accepting
        self.client.post(reverse("scouts_me:answer", args=[request.pk]), {"action": "accept"})
        request.refresh_from_db()
        self.assertEqual(request.status, "accepted")
        self.assertContains(self.client.get(reverse("scouts_me:inbox")), "x@y.sa")
        self.assertTrue(Notification.objects.filter(user=self.scout, title__contains="وافق").exists())

    def test_decline(self):
        request = self.send()
        services.respond(self.player, request, accept=False)
        self.assertEqual(request.status, "declined")
        with self.assertRaises(services.ScoutError):
            services.respond(self.player, request, accept=True)

    def test_trial_invitation(self):
        when = timezone.now() + timedelta(days=5)
        request = self.send("trial", trial_type="academy", title="تجربة أكاديمية", proposed_at=when, venue="ملعب النادي")
        self.assertEqual(request.get_status_display(), "بانتظار الرد")
        services.respond(self.player, request, accept=True)
        from bookings.models import Booking

        self.assertFalse(Booking.objects.exists())  # accepting books nothing

    def test_trial_in_the_past_rejected(self):
        self.client.force_login(self.scout)
        past = (timezone.localtime() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(reverse("scouting:contact", args=["p1"]), {"kind": "trial", "trial_type": "club", "title": "x",
                                                                    "message": "m", "scout_contact": "c", "proposed_at": past})
        self.assertFalse(ScoutRequest.objects.exists())

    def test_no_duplicate_pending(self):
        self.send()
        with self.assertRaises(services.ScoutError):
            self.send()
        self.send("trial", trial_type="club", title="x")  # another kind is fine

    def test_player_settings_respected(self):
        open_all(self.player, accept_contact=False)
        with self.assertRaises(services.ScoutError):
            self.send()
        hidden = make_player("hid3")
        with self.assertRaises(services.ScoutError):
            services.send_request(self.scout, hidden, "contact", message="x", scout_contact="y")

    def test_only_player_can_answer(self):
        request = self.send()
        other = make_player("other3")
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse("scouts_me:answer", args=[request.pk]), {"action": "accept"}).status_code, 404)
        request.refresh_from_db()
        self.assertEqual(request.status, "pending")
        self.assertTrue(ScoutAuditLog.objects.filter(action="denied", actor=other).exists())

    def test_other_scout_cannot_cancel(self):
        request = self.send()
        other = make_scout("s9", verified=True)
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse("scouting:requests"), {"request": request.pk}).status_code, 404)

    @override_settings(SCOUT_REQUESTS_PER_DAY=2)
    def test_rate_limit(self):
        players = [make_player(f"r{i}") for i in range(3)]
        for p in players:
            open_all(p)
        services.send_request(self.scout, players[0], "contact", message="x", scout_contact="y")
        services.send_request(self.scout, players[1], "contact", message="x", scout_contact="y")
        with self.assertRaises(services.ScoutError):
            services.send_request(self.scout, players[2], "contact", message="x", scout_contact="y")

    def test_report_blocks_scout(self):
        request = self.send()
        self.client.force_login(self.player)
        self.client.post(reverse("scouts_me:answer", args=[request.pk]), {"action": "report", "reason": "رسائل مزعجة"})
        request.refresh_from_db()
        self.assertTrue(request.reported)
        self.assertEqual(request.status, "declined")
        self.assertFalse(policy.can_view(self.scout, self.player))

    def test_expiry(self):
        request = self.send()
        ScoutRequest.objects.filter(pk=request.pk).update(created_at=timezone.now() - timedelta(days=30))
        services.expire_old()
        request.refresh_from_db()
        self.assertEqual(request.status, "expired")

    def test_scout_with_withdrawn_verification_cannot_contact(self):
        rookie = make_scout("rookie2", verified=False)  # verification withdrawn by staff
        with self.assertRaises(services.ScoutError):
            services.send_request(rookie, self.player, "contact", message="x", scout_contact="y")
