from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from notifications.models import Notification
from professionals import commentary, jobs, services
from professionals.models import Assessment, BadgeAward, BadgeDefinition, Kind, Recording

from .helpers import ProCase, audio_upload, commentary_test, minor, person, pro

FAKE = "professionals.tests.helpers.FakeSTT"


class RecordingTests(ProCase):
    def setUp(self):
        super().setUp()
        self.user = person("voice")
        self.test = commentary_test()

    def save(self, upload=None, **kwargs):
        kwargs.setdefault("consent", True)
        with self.captureOnCommitCallbacks(execute=True):
            return services.save_recording(self.user, upload or audio_upload(), test=self.test, **kwargs)

    def test_consent_required(self):
        with self.assertRaises(services.ProError):
            self.save(consent=False)
        self.assertEqual(Recording.objects.count(), 0)

    def test_fake_audio_rejected(self):
        with self.assertRaises(services.ProError):
            self.save(SimpleUploadedFile("x.webm", b"definitely not audio", content_type="audio/webm"))
        self.assertEqual(Recording.objects.count(), 0)

    def test_too_short_rejected(self):
        with self.assertRaises(services.ProError):
            self.save(audio_upload(2))

    def test_unready_test_rejected(self):
        self.test.timeline_verified = False
        self.test.save()
        with self.assertRaises(services.ProError):
            self.save()

    def test_no_provider_marks_unavailable_without_a_score(self):
        recording = self.save()
        assessment = Assessment.objects.get(recording=recording)
        self.assertEqual(assessment.status, Assessment.Status.UNAVAILABLE)
        self.assertIsNone(assessment.overall)
        self.assertEqual(assessment.scores, {})
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("professionals:recording", args=[recording.pk])), "مو مفعّلة")

    def test_rate_limit(self):
        with self.settings(PRO_ASSESSMENTS_PER_HOUR=1):
            self.save()
            with self.assertRaises(services.ProError):
                self.save()

    def test_scouts_cannot_record(self):
        from accounts.models import User
        with self.assertRaises(services.ProError):
            services.save_recording(person("sc", role=User.Role.SCOUT), audio_upload(), test=self.test, consent=True)

    def test_upload_endpoint_json(self):
        self.client.force_login(self.user)
        page = self.client.post(reverse("professionals:upload_recording"),
                                {"audio": audio_upload(), "test": self.test.pk, "consent": "1", "offset": "0.4"},
                                HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(page.status_code, 200)
        recording = Recording.objects.get()
        self.assertEqual(page.json()["url"], f"/pro/recordings/{recording.pk}/")
        self.assertAlmostEqual(recording.video_offset, 0.4)
        page = self.client.post(reverse("professionals:upload_recording"), {"audio": audio_upload(), "test": self.test.pk},
                                HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(page.status_code, 400)


@override_settings(PRO_STT_PROVIDER=FAKE)
class PipelineTests(ProCase):
    def setUp(self):
        super().setUp()
        self.user = person("caster")
        self.profile = pro(self.user, Kind.COMMENTATOR)
        self.test = commentary_test()
        self.badge = BadgeDefinition.objects.create(slug="goal-call", name="صوت الهدف", kind=Kind.COMMENTATOR, description="x",
                                                    commentary_test=self.test, pass_score=50)

    def record(self):
        with self.captureOnCommitCallbacks(execute=True):
            return services.save_recording(self.user, audio_upload(), test=self.test, consent=True)

    def test_full_pipeline(self):
        recording = self.record()
        assessment = Assessment.objects.get(recording=recording)
        self.assertEqual(assessment.status, Assessment.Status.COMPLETED, assessment.failure_reason)
        self.assertEqual(assessment.stt_provider, "fake")
        goal = next(e for e in assessment.events if e["kind"] == "goal")
        self.assertEqual(goal["status"], "matched")
        self.assertAlmostEqual(goal["latency"], 0.4, places=1)
        self.assertEqual(assessment.scores["event_accuracy"], 100)
        self.assertIsNotNone(assessment.overall)
        self.assertEqual(assessment.feedback_provider, "")  # no text model: plain feedback, nothing invented
        self.assertTrue(BadgeAward.objects.filter(user=self.user, badge=self.badge).exists())
        self.assertTrue(Notification.objects.filter(user=self.user, kind="pro", title__contains="نتيجة تعليقك").exists())
        self.client.force_login(self.user)
        page = self.client.get(reverse("professionals:recording", args=[recording.pk]))
        self.assertContains(page, "وصفته")

    def test_second_run_does_not_duplicate(self):
        recording = self.record()
        assessment = Assessment.objects.get(recording=recording)
        self.assertIsNone(jobs.assess(assessment.pk))  # already done: not claimed again
        self.record()
        self.assertEqual(BadgeAward.objects.filter(user=self.user, badge=self.badge).count(), 1)

    def test_fabricated_goal_lowers_accuracy(self):
        events = commentary.event_payload(self.test, 0)
        words = [(0.5, 0.9, "هدف"), (4.4, 4.8, "هدف")]
        results = commentary.match_events(events, words, 0)
        self.assertGreaterEqual(commentary.fabricated_goals(events, words, 0), 1)
        self.assertEqual(next(r for r in results if r["kind"] == "goal")["status"], "matched")

    def test_uncertain_events_need_review(self):
        from professionals.tests.helpers import FakeSTT
        old = FakeSTT.words
        FakeSTT.words = [("الجو", 1.4), ("جميل", 4.4), ("اليوم", 5.0)]
        try:
            recording = self.record()
        finally:
            FakeSTT.words = old
        assessment = Assessment.objects.get(recording=recording)
        self.assertEqual(assessment.status, Assessment.Status.NEEDS_REVIEW)
        self.assertIsNone(assessment.passed)
        self.assertFalse(BadgeAward.objects.filter(user=self.user).exists())

    def test_overall_skips_unmeasured_criteria(self):
        self.assertEqual(commentary.overall({"event_accuracy": 80, "timing": None}, {"event_accuracy": 25, "timing": 20}), 80)
        self.assertIsNone(commentary.overall({"timing": None}, {"timing": 20}))

    def test_test_weights_override(self):
        self.test.weights = {"event_accuracy": 50, "bogus": 99}
        self.assertEqual(commentary.weights_for(self.test)["event_accuracy"], 50)
        self.assertNotIn("bogus", commentary.weights_for(self.test))


class RecordingPrivacyTests(ProCase):
    def setUp(self):
        super().setUp()
        self.user = person("priv")
        self.profile = pro(self.user, Kind.COMMENTATOR)
        self.recording = services.save_recording(self.user, audio_upload(), consent=True, title="عينة")

    def test_private_until_published(self):
        audio = reverse("professionals:audio", args=[self.recording.pk])
        self.assertEqual(self.client.get(audio).status_code, 404)
        self.assertEqual(self.client.get(reverse("professionals:recording", args=[self.recording.pk])).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(audio).status_code, 200)
        self.client.post(reverse("professionals:recording_action", args=[self.recording.pk, "publish"]))
        self.client.logout()
        self.assertEqual(self.client.get(audio).status_code, 200)
        self.assertContains(self.client.get(self.profile.get_absolute_url()), "عينة")

    def test_minor_cannot_publish(self):
        kid = minor("kidvoice")
        recording = services.save_recording(kid, audio_upload(), consent=True)
        self.client.force_login(kid)
        self.client.post(reverse("professionals:recording_action", args=[recording.pk, "publish"]))
        recording.refresh_from_db()
        self.assertFalse(recording.is_published)

    def test_delete_removes_file(self):
        import os
        path = self.recording.audio.path
        self.client.force_login(self.user)
        self.client.post(reverse("professionals:recording_action", args=[self.recording.pk, "delete"]))
        self.assertFalse(os.path.exists(path))
        self.assertFalse(Recording.objects.filter(pk=self.recording.pk).exists())

    def test_others_cannot_act(self):
        self.client.force_login(person("intruder"))
        page = self.client.post(reverse("professionals:recording_action", args=[self.recording.pk, "delete"]))
        self.assertEqual(page.status_code, 404)

    def test_test_video_needs_login_and_ready_test(self):
        test = commentary_test(ready=False)
        url = reverse("professionals:commentary_video", args=[test.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        ready = commentary_test()
        self.assertEqual(self.client.get(reverse("professionals:commentary_video", args=[ready.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("professionals:commentary_test", args=[ready.pk])).status_code, 200)
