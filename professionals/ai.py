"""AI providers for the professional academies, kept behind small functions so they can be swapped.

- transcribe(): speech to text with word timestamps (OpenAI-compatible /audio/transcriptions, i.e. Whisper).
- ask_json(): a text model answering in JSON, for feedback wording and for grading written referee explanations.
  It reuses the assistant's provider settings (Claude, or an OpenAI-compatible API).

Neither ever sees raw audio judgments: the audio is measured locally (commentary.py) and the model only gets text.
When a provider isn't configured or fails, ProviderUnavailable is raised and callers record that honestly; no
result is ever made up.
"""
import json
import logging
import re
import uuid
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from django.conf import settings
from django.utils.module_loading import import_string

log = logging.getLogger(__name__)


class ProviderUnavailable(Exception):
    """The AI service isn't configured or didn't answer. The message is Arabic and safe to show."""


@dataclass
class Transcript:
    text: str
    duration: float | None
    words: list = field(default_factory=list)  # [{"word", "start", "end"}]
    segments: list = field(default_factory=list)  # [{"start", "end", "text", "avg_logprob", "no_speech_prob"}]
    provider: str = ""


STT_PRESETS = {
    "groq": ("https://api.groq.com/openai/v1", "whisper-large-v3"),
    "openai": ("https://api.openai.com/v1", "whisper-1"),
    "custom": ("", ""),
}


def stt_name():
    return settings.PRO_STT_PROVIDER or "none"


def stt_configured():
    name = stt_name()
    if name == "none":
        return False
    if "." in name:
        return True
    return bool(settings.PRO_STT_API_KEY)


def _multipart(fields, file_field, filename, data, mime):
    boundary = uuid.uuid4().hex
    body = bytearray()
    for name, value in fields:
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
             f"Content-Type: {mime}\r\n\r\n").encode()
    body += data + f"\r\n--{boundary}--\r\n".encode()
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def _http(url, body, content_type, key):
    """POST and decode JSON. Tests replace this."""
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": content_type, "Authorization": f"Bearer {key}",
                                              "User-Agent": "Taqseema/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=settings.PRO_AI_TIMEOUT) as response:  # noqa: S310 — configured URL
        return json.loads(response.read())


def _http_errors(error):
    if isinstance(error, urllib.error.HTTPError):
        code = error.code
        log.warning("AI provider HTTP %s: %s", code, error.read()[:300].decode(errors="replace"))
        if code == 401:
            return ProviderUnavailable("مفتاح خدمة الذكاء الاصطناعي ناقص أو غلط.")
        if code == 403:
            return ProviderUnavailable("خدمة الذكاء الاصطناعي رفضت الطلب، تأكد من صلاحيات المفتاح.")
        if code == 413:
            return ProviderUnavailable("التسجيل أكبر من اللي تقبله خدمة تحويل الصوت.")
        if code == 429:
            return ProviderUnavailable("خدمة الذكاء الاصطناعي عليها ضغط، بنعيد المحاولة بعدين.")
        return ProviderUnavailable("خدمة الذكاء الاصطناعي رجّعت خطأ، بنعيد المحاولة بعدين.")
    log.warning("AI provider unreachable: %s", error)
    return ProviderUnavailable("ما قدرنا نوصل لخدمة الذكاء الاصطناعي، بنعيد المحاولة بعدين.")


def transcribe(path, mime="audio/webm", language="ar"):
    name = stt_name()
    if name == "none":
        raise ProviderUnavailable("خدمة تحويل الصوت لنص مو مفعّلة في تقسيمة للحين، فالتقييم ينتظر تفعيلها.")
    if "." in name:  # a dotted path to a provider class: used by tests and for custom integrations
        return import_string(name)().transcribe(path, mime=mime, language=language)
    base, model = STT_PRESETS.get(name, STT_PRESETS["custom"])
    base = (settings.PRO_STT_BASE_URL or base).rstrip("/")
    model = settings.PRO_STT_MODEL or model
    if not base or not model or not settings.PRO_STT_API_KEY:
        raise ProviderUnavailable("خدمة تحويل الصوت لنص ناقصة إعدادات (PRO_STT_API_KEY).")
    with open(path, "rb") as handle:
        data = handle.read()
    fields = [("model", model), ("language", language), ("response_format", "verbose_json"), ("temperature", "0"),
              ("timestamp_granularities[]", "word"), ("timestamp_granularities[]", "segment")]
    extension = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav",
                 "audio/flac": "flac"}.get(mime, "webm")
    body, content_type = _multipart(fields, "file", f"recording.{extension}", data, mime)
    try:
        reply = _http(f"{base}/audio/transcriptions", body, content_type, settings.PRO_STT_API_KEY)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise _http_errors(error) from error
    return Transcript(
        text=(reply.get("text") or "").strip(),
        duration=reply.get("duration"),
        words=[{"word": w.get("word", ""), "start": float(w.get("start", 0)), "end": float(w.get("end", 0))}
               for w in reply.get("words") or []],
        segments=[{"start": float(s.get("start", 0)), "end": float(s.get("end", 0)), "text": s.get("text", ""),
                   "avg_logprob": s.get("avg_logprob"), "no_speech_prob": s.get("no_speech_prob")}
                  for s in reply.get("segments") or []],
        provider=f"{name}:{model}",
    )


# ---------------------------------------------------------------- text model (JSON answers)

JSON_BLOCK = re.compile(r"\{.*\}", re.S)


def _parse(text):
    match = JSON_BLOCK.search(text or "")
    if not match:
        raise ProviderUnavailable("ردّ الذكاء الاصطناعي ما كان بالصيغة المطلوبة.")
    try:
        return json.loads(match.group(0))
    except ValueError as error:
        raise ProviderUnavailable("ردّ الذكاء الاصطناعي ما كان بالصيغة المطلوبة.") from error


def llm_name():
    if not settings.ASSISTANT_ENABLED:
        return ""
    if settings.ASSISTANT_PROVIDER == "claude":
        return f"claude:{settings.ASSISTANT_MODEL}"
    return f"{settings.ASSISTANT_PROVIDER}:{settings.ASSISTANT_FREE_MODEL or 'default'}"


def ask_json(system, prompt):
    """Ask the configured text model for a JSON object. Raises ProviderUnavailable on any problem."""
    if not settings.ASSISTANT_ENABLED:
        raise ProviderUnavailable("خدمة الذكاء الاصطناعي موقفة.")
    if settings.ASSISTANT_PROVIDER == "claude":
        return _ask_claude(system, prompt)
    from assistant import free
    from assistant.agent import AssistantUnavailable

    try:
        base, model, key = free.config()
        payload = {"model": model, "max_tokens": 2000, "temperature": 0,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
        reply = free._post(f"{base}/chat/completions", payload, key)
        text = reply["choices"][0]["message"].get("content") or ""
    except AssistantUnavailable as error:
        raise ProviderUnavailable(str(error)) from error
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
        raise _http_errors(error) from error
    return _parse(free.THINKING.sub("", text))


def _ask_claude(system, prompt):
    from assistant.agent import FALLBACK_MODELS

    try:
        import anthropic
    except ImportError as error:
        raise ProviderUnavailable("مكتبة anthropic مو مثبتة.") from error
    extra = {}
    if settings.ASSISTANT_MODEL in FALLBACK_MODELS:
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        client = anthropic.Anthropic(timeout=float(settings.PRO_AI_TIMEOUT), max_retries=1)
        response = client.beta.messages.create(
            model=settings.ASSISTANT_MODEL, max_tokens=4000, system=system,
            messages=[{"role": "user", "content": prompt}], output_config={"effort": "low"}, **extra,
        )
    except TypeError as error:  # no credentials
        raise ProviderUnavailable("مفتاح Claude مو مضبوط.") from error
    except anthropic.APIError as error:
        log.warning("Claude error in professionals: %s", error)
        raise ProviderUnavailable("خدمة الذكاء الاصطناعي ما ردّت، بنعيد المحاولة بعدين.") from error
    if response.stop_reason == "refusal":
        raise ProviderUnavailable("خدمة الذكاء الاصطناعي رفضت الطلب.")
    return _parse("".join(block.text for block in response.content if block.type == "text"))
