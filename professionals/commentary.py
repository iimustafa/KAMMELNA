"""Commentary assessment: measure a recording against the test video's verified event timeline.

The pipeline keeps each step separate:
1. transcription with word timestamps (ai.transcribe);
2. audio analysis done here with numpy: loudness, pauses, energy after key moments;
3. event matching: for every verified event, look for words describing it inside its time window;
4. scoring with fixed formulas (weights are configurable), so the same recording always gets the same numbers;
5. feedback wording, optionally polished by a text model that receives only these numbers and results.

A criterion that can't be measured (no audio analysis, no confidence data, nothing clear in a window) is left
empty ("uncertain") and the weights of the rest are rescaled. Nothing is guessed.
"""
import math
import re
from collections import Counter

from django.conf import settings

from . import media
from .models import CommentaryEvent

CRITERIA = {
    "enthusiasm": "الحماس",
    "clarity": "وضوح الصوت",
    "event_accuracy": "دقة وصف الأحداث",
    "timing": "التوقيت",
    "fluency": "الطلاقة",
    "vocabulary": "المصطلحات الكروية",
    "reaction": "سرعة رد الفعل",
}

# ---------------------------------------------------------------- Arabic text

DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
NON_WORD = re.compile(r"[^\w\s]", re.U)
REPEATS = re.compile(r"(.)\1{2,}")  # جووووول -> جول


def normalize(text):
    text = DIACRITICS.sub("", text or "").lower()
    text = re.sub("[إأآٱ]", "ا", text).replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    text = NON_WORD.sub(" ", text)
    text = REPEATS.sub(r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


# Words that describe each kind of event (normalized forms). Admins can add more per event.
LEXICON = {
    "goal": ["هدف", "قول", "جول", "الشباك", "سجل", "يسجل", "اهداف", "goal", "يهز", "هز الشباك"],
    "save": ["يصد", "تصدي", "صدها", "صد", "الحارس", "انقاذ", "ينقذ", "يمسك", "امسك", "يبعدها", "save"],
    "chance": ["فرصه", "خطيره", "انفراد", "تسديده", "يسدد", "سدد", "شوت", "راسيه", "عرضيه", "chance", "خطر"],
    "miss": ["ضاعت", "اضاع", "ضيع", "العارضه", "القائم", "خارج", "برا", "بجانب", "فوق", "طايره", "miss"],
    "attack": ["هجمه", "مرتده", "يتقدم", "ينطلق", "انطلاقه", "تمريره", "يمرر", "مرر", "عمق", "هجوم", "بناء", "يبني"],
    "tackle": ["تدخل", "قطع", "يقطع", "افتكاك", "يشتت", "تشتيت", "ابعاد", "يبعد", "دفاع", "المدافع", "زحلقه"],
    "foul": ["خطا", "مخالفه", "فاول", "ضربه حره", "عرقله", "foul"],
    "card": ["بطاقه", "كرت", "انذار", "صفرا", "حمرا", "طرد", "card"],
    "corner": ["ركنيه", "زاويه", "كورنر", "corner"],
    "offside": ["تسلل", "اوفسايد", "offside"],
    "penalty": ["جزاء", "بلنتي", "بلانتي", "penalty", "ضربه جزاء"],
}
# Talking about a goal is fabricated if no goal happened nearby: these are the words that only fit a goal.
GOAL_ONLY = ["هدف", "قول", "جول", "الشباك", "سجل", "يسجل", "هز الشباك"]
FOOTBALL_TERMS = sorted({w for words in LEXICON.values() for w in words} | {
    "الكره", "الملعب", "الجناح", "الظهير", "المهاجم", "الوسط", "خط الدفاع", "منتصف الملعب", "استحواذ", "ضغط",
    "رمية تماس", "ضربه مرمي", "المرمي", "الشوط", "الحكم", "صافره", "المدرب", "تبديل", "التشكيله", "الكابتن",
})
EARLY = 1.0  # a description up to 1 s before an event still counts (commentators anticipate)


def _keywords(event):
    extra = [normalize(k) for k in event["keywords"].split(",") if k.strip()] if event.get("keywords") else []
    return [normalize(k) for k in LEXICON.get(event["kind"], [])] + extra


def _contains(text, words):
    padded = f" {text} "
    return [w for w in words if w and (f" {w} " in padded or (len(w) > 3 and w in text))]


# ---------------------------------------------------------------- timing of words

def word_times(transcript):
    """[(start, end, normalized word)] from word timestamps, else spread evenly over each segment."""
    if transcript.words:
        return [(w["start"], w["end"], normalize(w["word"])) for w in transcript.words if normalize(w["word"])]
    rows = []
    for segment in transcript.segments:
        tokens = normalize(segment["text"]).split()
        if not tokens:
            continue
        step = max(segment["end"] - segment["start"], 0.01) / len(tokens)
        rows += [(segment["start"] + i * step, segment["start"] + (i + 1) * step, t) for i, t in enumerate(tokens)]
    return rows


def _text_between(words, start, end):
    return " ".join(w for s, e, w in words if e >= start and s <= end)


# ---------------------------------------------------------------- audio analysis

FRAME = 0.05  # seconds


def audio_features(path):
    """Loudness per 50 ms frame and derived numbers, or {} when the audio can't be decoded here."""
    import numpy as np

    samples = media.decode_pcm(path)
    if samples is None or len(samples) < media.SAMPLE_RATE:
        return {}
    size = int(media.SAMPLE_RATE * FRAME)
    frames = samples[: len(samples) // size * size].reshape(-1, size)
    rms = np.sqrt(np.mean(frames ** 2, axis=1)) + 1e-9
    db = 20 * np.log10(rms)
    floor = float(np.percentile(db, 10))
    voiced = db > max(floor + 10, -50)
    voiced_db = db[voiced]
    if voiced_db.size < 10:
        return {"duration": len(samples) / media.SAMPLE_RATE, "voiced_ratio": float(voiced.mean()), "silent": True}
    pauses, run = [], 0
    for is_voiced in voiced:
        if is_voiced:
            if run:
                pauses.append(run * FRAME)
            run = 0
        else:
            run += 1
    return {
        "duration": round(len(samples) / media.SAMPLE_RATE, 2),
        "voiced_ratio": round(float(voiced.mean()), 3),
        "median_db": round(float(np.median(voiced_db)), 2),
        "range_db": round(float(np.percentile(voiced_db, 95) - np.percentile(voiced_db, 50)), 2),
        "long_pauses": sum(1 for p in pauses if p >= 2.5),
        "db": [round(float(v), 1) for v in db],  # kept for event windows; trimmed before saving
    }


def _energy_boost(features, start, seconds=3.0):
    """How much louder (dB) the voice gets right after a moment, compared with the speaker's usual level."""
    db = features.get("db")
    if not db or "median_db" not in features:
        return None
    a, b = int(start / FRAME), int((start + seconds) / FRAME)
    window = db[max(a, 0): max(b, 0)]
    if not window:
        return None
    return max(window) - features["median_db"]


# ---------------------------------------------------------------- event matching

def match_events(events, words, offset, judge=None):
    """For each verified event: matched / premature / missed / uncertain, with the reaction latency.

    ``offset``: where the video's second 0 falls inside the recording. ``judge(event, text)`` may settle an
    uncertain window (True / False / None); without it the event stays uncertain.
    """
    results = []
    for event in events:
        at = event["at_seconds"] + offset
        window = event["window_seconds"]
        keywords = _keywords(event)
        hits = [(s, w) for s, e, w in words if at - EARLY <= s <= at + window and _contains(w, keywords)]
        # phrases split across words ("هز الشباك"): check the joined window text too
        text = _text_between(words, at - EARLY, at + window)
        row = {"kind": event["kind"], "label": event["label"], "at": event["at_seconds"], "description": event["description"],
               "is_key": event["is_key"], "heard": text[:200], "offset": offset}
        if hits:
            first = min(s for s, _ in hits)
            row.update(status="matched", latency=round(max(first - at, 0.0), 2), words=sorted({w for _, w in hits})[:6])
        elif _contains(text, keywords):
            row.update(status="matched", latency=None, words=_contains(text, keywords)[:6])
        else:
            before = _text_between(words, at - 8, at - EARLY)
            if event["kind"] == "goal" and _contains(before, GOAL_ONLY):  # announced the goal before it happened
                row.update(status="premature", latency=None)
            elif not text.strip():
                row.update(status="missed", latency=None)
            else:
                verdict = judge(event, text) if judge else None
                if verdict is True:
                    row.update(status="matched", latency=None, judged=True)
                elif verdict is False:
                    row.update(status="missed", latency=None, judged=True)
                else:
                    row.update(status="uncertain", latency=None)
        results.append(row)
    return results


def fabricated_goals(events, words, offset):
    """Goal calls where no verified goal is anywhere near: describing something that didn't happen."""
    goal_times = [e["at_seconds"] + offset for e in events if e["kind"] in ("goal", "penalty")]
    calls = [s for s, e, w in words if _contains(w, GOAL_ONLY)]
    lonely, last = 0, -99.0
    for start in calls:
        if start - last < 4:  # one shout spread over several words counts once
            continue
        last = start
        if not any(g - 3 <= start <= g + 15 for g in goal_times):
            lonely += 1
    return lonely


# ---------------------------------------------------------------- scoring

def clamp(value, low=0.0, high=100.0):
    return max(low, min(high, value))


def _scale(value, worst, best):
    """0 at ``worst``, 100 at ``best`` (works both ways round)."""
    if best == worst:
        return 100.0
    return clamp((value - worst) / (best - worst) * 100)


def score(events_result, fabricated, transcript, words, features, duration):
    scores = {}
    determinable = [r for r in events_result if r["status"] in ("matched", "missed", "premature")]
    if determinable:
        good = sum(1 for r in determinable if r["status"] == "matched") + 0.5 * sum(1 for r in determinable if r["status"] == "premature")
        scores["event_accuracy"] = clamp(good / len(determinable) * 100 - 15 * fabricated)
    else:
        scores["event_accuracy"] = None

    timed = [r for r in events_result if r["status"] in ("matched", "premature")]
    if timed:
        per_event = []
        for r in timed:
            if r["status"] == "premature":
                per_event.append(0.0)
            elif r.get("latency") is None:
                continue
            else:
                per_event.append(100.0 if r["latency"] <= 1.5 else _scale(r["latency"], 8.0, 1.5))
        scores["timing"] = round(sum(per_event) / len(per_event), 1) if per_event else None
    else:
        scores["timing"] = 0.0 if determinable else None

    key = [r for r in events_result if r["is_key"] and r["status"] == "matched" and r.get("latency") is not None]
    if key:
        speed = [_scale(r["latency"], 4.0, 1.0) for r in key]
        boosts = [b for b in (_energy_boost(features, r["at"] + r.get("offset", 0)) for r in key) if b is not None]
        reaction = sum(speed) / len(speed)
        if boosts:
            reaction = 0.7 * reaction + 0.3 * _scale(sum(boosts) / len(boosts), 0.0, 8.0)
        scores["reaction"] = round(reaction, 1)
    else:
        scores["reaction"] = None

    if features and not features.get("silent") and "range_db" in features:
        dynamic = _scale(features["range_db"], 4.0, 16.0)
        key_boosts = [b for b in (_energy_boost(features, r["at"] + r.get("offset", 0)) for r in events_result if r["is_key"]) if b is not None]
        scores["enthusiasm"] = round(0.5 * dynamic + 0.5 * _scale(sum(key_boosts) / len(key_boosts), 0.0, 9.0), 1) if key_boosts else round(dynamic, 1)
    else:
        scores["enthusiasm"] = None

    confident = [s for s in transcript.segments if s.get("avg_logprob") is not None]
    if confident:
        weight = sum(max(s["end"] - s["start"], 0.1) for s in confident)
        logprob = sum(s["avg_logprob"] * max(s["end"] - s["start"], 0.1) for s in confident) / weight
        no_speech = sum((s.get("no_speech_prob") or 0) * max(s["end"] - s["start"], 0.1) for s in confident) / weight
        scores["clarity"] = round(_scale(math.exp(logprob), 0.35, 0.85) * (1 - min(no_speech, 0.8)), 1)
    else:
        scores["clarity"] = None

    tokens = [w for _, _, w in words]
    minutes = max(duration, 1.0) / 60
    if len(tokens) >= 5:
        repeats = sum(1 for a, b in zip(tokens, tokens[1:]) if a == b and len(a) > 2)
        wpm = len(tokens) / minutes
        pauses = features.get("long_pauses") if features else None
        if pauses is None:  # fall back on gaps between words
            starts = [s for s, _, _ in words]
            pauses = sum(1 for a, b in zip(starts, starts[1:]) if b - a >= 2.5)
        fluency = 100 - min(40.0, pauses / minutes * 8) - min(30.0, repeats / len(tokens) * 300)
        if wpm < 70 or wpm > 230:
            fluency -= 15
        scores["fluency"] = round(clamp(fluency), 1)
        used = {term for term in FOOTBALL_TERMS if _contains(" ".join(tokens), [term])}
        scores["vocabulary"] = round(_scale(len(used) / max(minutes, 0.5), 2.0, 10.0), 1)
    else:
        scores["fluency"] = None
        scores["vocabulary"] = None
    return {k: (round(v, 1) if v is not None else None) for k, v in scores.items()}


def weights_for(test):
    weights = dict(settings.PRO_COMMENTARY_WEIGHTS)
    for key, value in (test.weights or {}).items():
        if key in CRITERIA and isinstance(value, (int, float)) and value >= 0:
            weights[key] = value
    return weights


def overall(scores, weights):
    known = {k: v for k, v in scores.items() if v is not None and weights.get(k)}
    total = sum(weights[k] for k in known)
    if not total:
        return None
    return round(sum(v * weights[k] for k, v in known.items()) / total, 1)


# ---------------------------------------------------------------- feedback

def plain_feedback(scores, events_result, fabricated):
    """Strengths and improvements written from the measured numbers only."""
    strengths, improvements = [], []
    tips = {
        "enthusiasm": ("صوتك فيه حماس وتنويع واضح.", "ارفع طاقة صوتك في اللحظات الكبيرة ونوّع نبرتك."),
        "clarity": ("كلامك واضح ومفهوم.", "خلّ نطقك أوضح وابعد عن الضوضاء وقرّب المايك."),
        "event_accuracy": ("وصفت الأحداث اللي صارت فعلًا بدقة.", "ركّز على وصف كل حدث مهم يصير قدامك."),
        "timing": ("توقيتك متزامن مع اللعب.", "حاول توصف الحدث وقت ما يصير بدون تأخير."),
        "fluency": ("كلامك متصل وسلس.", "قلّل الوقفات الطويلة والتكرار."),
        "vocabulary": ("مصطلحاتك الكروية غنية.", "استخدم مصطلحات كروية أكثر وأدق."),
        "reaction": ("ردة فعلك سريعة في اللحظات المهمة.", "خلّ ردة فعلك أسرع لما يصير هدف أو تصدي."),
    }
    for key, value in scores.items():
        if value is None:
            continue
        if value >= 75:
            strengths.append(tips[key][0])
        elif value < 55:
            improvements.append(tips[key][1])
    missed = [r["label"] for r in events_result if r["status"] == "missed"]
    if missed:
        improvements.append("فاتك وصف: " + "، ".join(missed[:5]) + ".")
    if any(r["status"] == "premature" for r in events_result):
        improvements.append("لا تعلن الهدف أو التصدي قبل ما يصير.")
    if fabricated:
        improvements.append(f"ذكرت هدف {fabricated} مرة في وقت ما فيه هدف. وصف بس اللي تشوفه.")
    return strengths, improvements


FEEDBACK_SYSTEM = """You write short coaching feedback in Saudi Arabic for a football commentator on KAMMELNA.
You receive measured results only. Rules: never change or invent numbers, events, or criteria; never mention events \
that are not in the list; do not claim this is an official broadcasting certification. Reply as JSON: \
{"explanation": "<3-5 sentences in Saudi Arabic>"}"""

JUDGE_SYSTEM = """You check whether a short Arabic commentary excerpt describes one specific football event that is \
known to have happened. You get the verified event description and the words spoken in its time window. Do not \
assume anything beyond that text. Reply as JSON: {"describes": "yes" | "no" | "uncertain"}. Use "uncertain" when the \
text is ambiguous."""


def event_payload(test, offset):
    return [{"kind": e.kind, "label": e.get_kind_display(), "at_seconds": e.at_seconds, "window_seconds": e.window_seconds,
             "description": e.description, "keywords": e.keywords, "is_key": e.is_key, "offset": offset}
            for e in CommentaryEvent.objects.filter(test=test).order_by("at_seconds")]
