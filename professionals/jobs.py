"""Long work (speech-to-text, AI grading) off the request, without a task queue.

``later(func, pk)`` runs ``func(pk)`` after the current transaction commits, on a background thread (the same
approach as Web Push in notifications/push.py). The job's own row records its status, so a crash leaves a visible
state; ``manage.py process_pro_assessments`` (run from cron) picks up anything queued or stuck.
Duplicates are prevented by claiming the row with select_for_update before working on it.
"""
import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from notifications import routing
from notifications.models import Notification
from notifications.services import notify, notify_many

from . import ai, badges, commentary
from .models import Assessment

log = logging.getLogger(__name__)
STUCK_AFTER = timedelta(minutes=15)


def _run(func, pk):
    close_old_connections()
    try:
        func(pk)
    except Exception:  # noqa: BLE001 — logged; the row keeps its status for the retry command
        log.exception("Background job %s(%s) failed", getattr(func, "__name__", func), pk)
    finally:
        close_old_connections()


def later(func, pk):
    def start():
        if settings.PRO_ASSESS_IN_BACKGROUND:
            threading.Thread(target=_run, args=(func, pk), daemon=False, name=f"pro-{func.__name__}-{pk}").start()
        else:
            func(pk)
    transaction.on_commit(start)


# ---------------------------------------------------------------- commentary

def _claim(pk):
    with transaction.atomic():
        assessment = Assessment.objects.select_for_update().filter(pk=pk).first()
        if assessment is None or assessment.status != Assessment.Status.QUEUED:
            return None  # already taken by another worker, or not waiting
        assessment.status = Assessment.Status.PROCESSING
        assessment.started_at = timezone.now()
        assessment.tries += 1
        assessment.save(update_fields=["status", "started_at", "tries"])
    return assessment


def _judge():
    """An optional text-model check for windows where speech was heard but no event word matched."""
    if not ai.llm_name():
        return None

    def judge(event, text):
        try:
            reply = ai.ask_json(commentary.JUDGE_SYSTEM, f"Verified event: {event['label']} — {event['description']}\nSpoken words: {text}")
        except ai.ProviderUnavailable:
            return None
        return {"yes": True, "no": False}.get(str(reply.get("describes", "")).lower())
    return judge


def assess(pk):
    """Run the commentary pipeline for one queued assessment."""
    assessment = _claim(pk)
    if assessment is None:
        return None
    recording, test = assessment.recording, assessment.test
    url = f"/pro/recordings/{recording.pk}/"
    try:
        transcript = ai.transcribe(recording.audio.path, mime=recording.mime or "audio/webm")
    except ai.ProviderUnavailable as error:
        assessment.status = Assessment.Status.UNAVAILABLE
        assessment.failure_reason = str(error)[:300]
        assessment.save(update_fields=["status", "failure_reason"])
        return assessment
    except Exception as error:  # noqa: BLE001
        log.exception("Transcription failed for assessment %s", pk)
        return _fail(assessment, "صار خلل في تحويل الصوت لنص.", url, error)

    try:
        features = commentary.audio_features(recording.audio.path)
        events = commentary.event_payload(test, recording.video_offset)
        words = commentary.word_times(transcript)
        judge = _judge()
        results = commentary.match_events(events, words, recording.video_offset, judge=judge)
        fabricated = commentary.fabricated_goals(events, words, recording.video_offset)
        duration = transcript.duration or features.get("duration") or recording.duration
        scores = commentary.score(results, fabricated, transcript, words, features, duration)
        weights = commentary.weights_for(test)
        total = commentary.overall(scores, weights)
        strengths, improvements = commentary.plain_feedback(scores, results, fabricated)
    except Exception as error:  # noqa: BLE001
        log.exception("Commentary analysis failed for assessment %s", pk)
        return _fail(assessment, "صار خلل في تحليل التسجيل.", url, error)

    explanation, provider = _explain(test, scores, results, fabricated)
    features.pop("db", None)
    features["fabricated_goal_calls"] = fabricated
    assessment.stt_provider = transcript.provider
    assessment.feedback_provider = provider
    assessment.transcript = transcript.text[:20000]
    assessment.words = [{"s": round(s, 2), "w": w} for s, _, w in words][:4000]
    assessment.features = features
    assessment.events = [{k: v for k, v in r.items() if k != "offset"} for r in results]
    assessment.scores = scores
    assessment.weights = weights
    assessment.overall = total
    assessment.strengths, assessment.improvements, assessment.explanation = strengths, improvements, explanation
    assessment.failure_reason = ""
    assessment.completed_at = timezone.now()
    if scores.get("event_accuracy") is None or total is None:
        assessment.status, assessment.passed = Assessment.Status.NEEDS_REVIEW, None
    else:
        assessment.status = Assessment.Status.COMPLETED
        assessment.passed = total >= test.pass_score
    assessment.save()

    if assessment.status == Assessment.Status.COMPLETED:
        notify(recording.user, Notification.Kind.PRO, "نتيجة تعليقك جاهزة 🎙",
               f"{test}: {total:g} من ١٠٠ — تقييم آلي من تقسيمة.", url, key=f"assessment-{pk}-done",
               event="pro.assessment_completed",
               details=[("الاختبار", test.title), ("الدرجة", f"{total:g}"), ("النتيجة", "ناجح" if assessment.passed else "ما وصل للنجاح")])
        badges.for_commentary(assessment)
    else:
        notify(recording.user, Notification.Kind.PRO, "تسجيلك يحتاج مراجعة 📝",
               f"{test}: ما قدرنا نحدد دقة وصف الأحداث آليًا، فبتراجعه الإدارة.", url, key=f"assessment-{pk}-review",
               event="pro.assessment_review")
        notify_many(routing.admins(), Notification.Kind.ADMIN, "تقييم تعليق ينتظر مراجعتك", f"{recording.user} — {test}.",
                    f"/admin/professionals/assessment/{pk}/change/", key=f"assessment-{pk}-admin")
    return assessment


def _explain(test, scores, results, fabricated):
    """A short coaching paragraph. The text model only rewords measured results; failure falls back to plain text."""
    lines = [f"{commentary.CRITERIA[k]}: {v if v is not None else 'غير مؤكد'}" for k, v in scores.items()]
    events = [f"{r['label']} @ {r['at']:g}s → {r['status']}" for r in results]
    plain = "تقييم آلي مبني على مقارنة تسجيلك بالأحداث المتحقق منها في الفيديو. " + (
        "المعايير اللي كتبنا عندها «غير مؤكد» ما قدرنا نقيسها بثقة، فما دخلت في الدرجة.")
    if not ai.llm_name():
        return plain, ""
    try:
        reply = ai.ask_json(commentary.FEEDBACK_SYSTEM,
                            f"Test: {test.title}\nScores (0-100):\n" + "\n".join(lines) + "\nEvents:\n" + "\n".join(events) +
                            f"\nGoal calls with no goal: {fabricated}")
    except ai.ProviderUnavailable:
        return plain, ""
    text = str(reply.get("explanation") or "").strip()
    return (text[:1200] if text else plain), ai.llm_name()


def _fail(assessment, reason, url, error=None):
    assessment.status = Assessment.Status.FAILED
    assessment.failure_reason = reason
    assessment.save(update_fields=["status", "failure_reason"])
    notify(assessment.recording.user, Notification.Kind.PRO, "ما قدرنا نكمل تقييم تسجيلك",
           f"{reason} تقدر تعيد المحاولة من صفحة التسجيل.", url, key=f"assessment-{assessment.pk}-failed-{assessment.tries}",
           event="pro.assessment_failed")
    return assessment


def retry(assessment):
    """Put a failed, unavailable or stuck assessment back in the queue (never a completed one)."""
    with transaction.atomic():
        assessment = Assessment.objects.select_for_update().get(pk=assessment.pk)
        stuck = assessment.status == Assessment.Status.PROCESSING and assessment.started_at and (
            timezone.now() - assessment.started_at > STUCK_AFTER)
        if assessment.status not in (Assessment.Status.FAILED, Assessment.Status.UNAVAILABLE) and not stuck:
            return False
        assessment.status = Assessment.Status.QUEUED
        assessment.save(update_fields=["status"])
    later(assess, assessment.pk)
    return True


def pending():
    """Queued assessments, and processing ones that look stuck, for the cron command."""
    cutoff = timezone.now() - STUCK_AFTER
    return Assessment.objects.filter(status=Assessment.Status.QUEUED) | Assessment.objects.filter(
        status=Assessment.Status.PROCESSING, started_at__lt=cutoff)
