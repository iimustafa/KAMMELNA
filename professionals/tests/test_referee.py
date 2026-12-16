from datetime import date, timedelta
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from professionals import badges, referee
from professionals.models import (
    BadgeAward, BadgeDefinition, Kind, LawVersion, RefereeAnswer, RefereeAttempt, RefereeChoice, RefereeQuestion, RefereeTest,
    RefereeTopic,
)

from .helpers import ProCase, person, pro


def question(topic, law, *, kind="choice", correct="ركلة حرة غير مباشرة", wrong=("ركلة جزاء", "استئناف بإسقاط الكرة"),
             status="reviewed", ambiguous=False, difficulty=2):
    q = RefereeQuestion.objects.create(topic=topic, law_version=law, law_reference="القانون 11", kind=kind, difficulty=difficulty,
                                       prompt="حالة تسلل", reference_explanation="شرح الخبير", key_points="موقف التسلل\nالتدخل في اللعب",
                                       status=status, is_ambiguous=ambiguous)
    RefereeChoice.objects.create(question=q, text=correct, is_correct=True, order=0)
    for i, text in enumerate(wrong, 1):
        RefereeChoice.objects.create(question=q, text=text, order=i)
    return q


class RefereeCase(ProCase):
    def setUp(self):
        super().setUp()
        self.law = LawVersion.objects.create(name="قوانين اختبار 2025/26", effective_from=date(2025, 7, 1), is_current=True)
        self.topic = RefereeTopic.objects.get(slug="law-11")
        self.user = person("whistle")
        pro(self.user, Kind.REFEREE, show_assessments=True)

    def make_test(self, level="laws", count=3, **extra):
        test = RefereeTest.objects.create(title="اختبار التسلل", level=level, law_version=self.law, question_count=count,
                                          pass_score=70, is_active=True, **extra)
        test.topics.add(self.topic)
        return test

    def answer_all(self, attempt, pick_correct=True, why=""):
        data = {}
        for a in attempt.answers.select_related("question"):
            choice = a.question.choices.filter(is_correct=pick_correct).first()
            data[a.pk] = (choice.pk, why)
        return data


class QuestionBankTests(RefereeCase):
    def test_pool_only_reviewed_questions_of_the_test_law_version(self):
        good = question(self.topic, self.law)
        question(self.topic, self.law, status="draft")
        old = LawVersion.objects.create(name="قديم", effective_from=date(2020, 1, 1))
        question(self.topic, old)
        question(self.topic, self.law, kind="video")
        self.assertEqual(list(self.make_test().pool()), [good])

    def test_advanced_takes_hard_only(self):
        question(self.topic, self.law, difficulty=2)
        hard = question(self.topic, self.law, difficulty=3)
        self.assertEqual(list(self.make_test(level="advanced").pool()), [hard])

    def test_start_reuses_open_attempt_and_records_law_version(self):
        for _ in range(4):
            question(self.topic, self.law)
        test = self.make_test()
        attempt = referee.start(self.user, test)
        self.assertEqual(attempt.law_version, self.law)
        self.assertEqual(attempt.answers.count(), 3)
        self.assertEqual(referee.start(self.user, test).pk, attempt.pk)

    def test_empty_pool_refuses(self):
        with self.assertRaises(referee.RefereeError):
            referee.start(self.user, self.make_test())


class GradingTests(RefereeCase):
    def test_mcq_graded_from_answer_key_without_ai(self):
        for _ in range(3):
            question(self.topic, self.law)
        attempt = referee.start(self.user, self.make_test())
        with mock.patch("professionals.ai.ask_json") as ask:
            attempt = referee.submit(attempt, self.answer_all(attempt))
        ask.assert_not_called()
        self.assertEqual(attempt.status, RefereeAttempt.Status.COMPLETED)
        self.assertEqual(attempt.score, 100)
        self.assertTrue(attempt.passed)

    def test_wrong_answers_fail(self):
        for _ in range(3):
            question(self.topic, self.law)
        attempt = referee.start(self.user, self.make_test())
        attempt = referee.submit(attempt, self.answer_all(attempt, pick_correct=False))
        self.assertEqual(attempt.score, 0)
        self.assertFalse(attempt.passed)

    def test_cannot_submit_twice(self):
        question(self.topic, self.law)
        attempt = referee.start(self.user, self.make_test(count=1))
        referee.submit(attempt, self.answer_all(attempt))
        with self.assertRaises(referee.RefereeError):
            referee.submit(attempt, self.answer_all(attempt))

    def test_late_submission_expires(self):
        question(self.topic, self.law)
        attempt = referee.start(self.user, self.make_test(count=1, time_limit_minutes=5))
        RefereeAttempt.objects.filter(pk=attempt.pk).update(deadline=timezone.now() - timedelta(minutes=5))
        attempt.refresh_from_db()
        attempt = referee.submit(attempt, self.answer_all(attempt))
        self.assertEqual(attempt.status, RefereeAttempt.Status.EXPIRED)
        self.assertEqual(attempt.score, 0)

    def video_attempt(self, reply, pick_correct=True, why="لأنه في موقف تسلل وتدخل في اللعب"):
        question(self.topic, self.law, kind="video")
        attempt = referee.start(self.user, self.make_test(level="video", count=1))
        with mock.patch("professionals.ai.ask_json", return_value=reply), \
                mock.patch("professionals.ai.llm_name", return_value="test-model"), \
                self.captureOnCommitCallbacks(execute=True):
            attempt = referee.submit(attempt, self.answer_all(attempt, pick_correct, why))
        attempt.refresh_from_db()
        return attempt, attempt.answers.get()

    def test_video_explanation_graded(self):
        attempt, answer = self.video_attempt({"score": 90, "verdict": "correct", "covered_points": ["موقف التسلل"],
                                              "missing_points": [], "wrong_reasoning": [], "summary": "شرح ممتاز"})
        self.assertEqual(answer.score, 96.0)  # 60 decision + 0.4 * 90
        self.assertEqual(answer.verdict, "correct")
        self.assertEqual(attempt.status, RefereeAttempt.Status.COMPLETED)

    def test_wrong_decision_caps_explanation(self):
        _, answer = self.video_attempt({"score": 95, "verdict": "correct", "summary": "x"}, pick_correct=False)
        self.assertFalse(answer.decision_correct)
        self.assertEqual(answer.score, 12.0)  # 0 + 0.4 * 30
        self.assertEqual(answer.verdict, "incorrect")

    def test_uncertain_model_goes_to_review(self):
        attempt, answer = self.video_attempt({"score": 50, "verdict": "uncertain", "summary": "غير واضح"})
        self.assertTrue(answer.needs_review)
        self.assertEqual(attempt.status, RefereeAttempt.Status.NEEDS_REVIEW)
        self.assertIsNone(attempt.passed)

    def test_no_model_goes_to_review(self):
        question(self.topic, self.law, kind="video")
        attempt = referee.start(self.user, self.make_test(level="video", count=1))
        with self.captureOnCommitCallbacks(execute=True):
            referee.submit(attempt, self.answer_all(attempt, True, "شرح"))
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, RefereeAttempt.Status.NEEDS_REVIEW)

    def test_ambiguous_question_not_auto_graded(self):
        question(self.topic, self.law, ambiguous=True)
        attempt = referee.start(self.user, self.make_test(count=1))
        attempt = referee.submit(attempt, self.answer_all(attempt))
        self.assertEqual(attempt.answers.get().verdict, RefereeAnswer.Verdict.AMBIGUOUS)
        self.assertEqual(attempt.status, RefereeAttempt.Status.NEEDS_REVIEW)


class BadgeTests(RefereeCase):
    def setUp(self):
        super().setUp()
        for _ in range(3):
            question(self.topic, self.law)
        self.test = self.make_test()
        self.badge = BadgeDefinition.objects.create(slug="offside", name="قارئ التسلل", kind=Kind.REFEREE, description="x",
                                                    referee_test=self.test, pass_score=80)

    def pass_once(self):
        attempt = referee.start(self.user, self.test)
        return referee.submit(attempt, self.answer_all(attempt))

    def test_badge_awarded_once_with_law_version(self):
        self.pass_once()
        self.pass_once()
        awards = BadgeAward.objects.filter(user=self.user, badge=self.badge)
        self.assertEqual(awards.count(), 1)
        self.assertEqual(awards.get().law_version, self.law)
        self.assertFalse(awards.get().is_public)

    def test_badge_private_until_shown(self):
        self.pass_once()
        award = BadgeAward.objects.get()
        profile_url = self.user.pro_profiles.get().get_absolute_url()
        self.assertNotContains(self.client.get(profile_url), "قارئ التسلل")
        self.client.force_login(self.user)
        self.client.post(reverse("professionals:badges"), {"award": award.pk, "public": "1"})
        self.client.logout()
        page = self.client.get(profile_url)
        self.assertContains(page, "قارئ التسلل")
        self.assertContains(page, "مو رخص أو اعتمادات رسمية")

    def test_outdated_law_outdates_badges(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory

        from professionals.models import LawVersion as LV
        self.pass_once()
        admin_user = person("boss")
        admin_user.is_staff = admin_user.is_superuser = True
        admin_user.save()
        request = RequestFactory().post("/")
        request.user = admin_user
        request._messages = mock.MagicMock()
        from professionals.admin import mark_outdated
        mark_outdated(site._registry[LV], request, LV.objects.filter(pk=self.law.pk))
        self.assertEqual(BadgeAward.objects.get().status, BadgeAward.Status.OUTDATED)
        self.assertFalse(RefereeQuestion.objects.filter(law_version=self.law, status="reviewed").exists())

    def test_expiry(self):
        self.badge.validity_days = 1
        self.badge.save()
        self.pass_once()
        self.assertEqual(badges.expire_due(timezone.now() + timedelta(days=2)), 1)
        self.assertEqual(BadgeAward.objects.get().status, BadgeAward.Status.EXPIRED)


class RefereePagesTests(RefereeCase):
    def test_take_and_result_pages(self):
        for _ in range(2):
            question(self.topic, self.law)
        test = self.make_test(count=2)
        self.client.force_login(self.user)
        page = self.client.post(reverse("professionals:referee_start", args=[test.pk]))
        attempt = RefereeAttempt.objects.get()
        self.assertRedirects(page, reverse("professionals:attempt", args=[attempt.pk]), fetch_redirect_response=False)
        page = self.client.get(reverse("professionals:attempt", args=[attempt.pk]))
        self.assertContains(page, "حالة تسلل")
        self.assertNotContains(page, "شرح الخبير")  # the reference answer isn't leaked while taking
        data = {f"choice-{a.pk}": a.question.correct_choice.pk for a in attempt.answers.select_related("question")}
        self.client.post(reverse("professionals:attempt", args=[attempt.pk]), data)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, RefereeAttempt.Status.COMPLETED)
        self.assertContains(self.client.get(reverse("professionals:attempt", args=[attempt.pk])), "شرح الخبير")
        self.client.force_login(person("snoop"))
        self.assertEqual(self.client.get(reverse("professionals:attempt", args=[attempt.pk])).status_code, 404)
