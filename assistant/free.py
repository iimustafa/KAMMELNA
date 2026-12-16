"""The assistant on a free, OpenAI-compatible chat API: Google Gemini (free tier), Groq, or Ollama on your machine.

Same grounding as the Claude agent: the same system prompt, the same tools from tools.py, and the same per-turn
[سياق] line. Chosen with ASSISTANT_PROVIDER in .env; see PROVIDERS for the presets.
"""
import json
import logging
import re
import urllib.error
import urllib.request

from django.conf import settings

from . import tools
from .agent import MAX_TOOL_ROUNDS, AssistantUnavailable, _context_line, record, system_for

log = logging.getLogger(__name__)
THINKING = re.compile(r"<think>.*?</think>", re.S)  # some open models (Qwen) write their reasoning inline

# name: (base URL, default model, needs an API key)
PROVIDERS = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.5-flash-lite", True),
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b", True),
    "ollama": ("http://localhost:11434/v1", "qwen3", False),
    "custom": ("", "", True),
}


def _strip(schema):
    """Some providers (Gemini) reject JSON-schema keys they don't support, such as additionalProperties."""
    if isinstance(schema, dict):
        return {k: _strip(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [_strip(v) for v in schema]
    return schema


def _functions(defs):
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": _strip(t["input_schema"])}}
            for t in defs]


FUNCTIONS = _functions(tools.TOOLS)
ORGANIZER_FUNCTIONS = _functions(tools.ORGANIZER_TOOLS)
PROVIDER_FUNCTIONS = _functions(tools.PROVIDER_TOOLS)


def functions_for(user):
    return {"organizer": ORGANIZER_FUNCTIONS, "provider": PROVIDER_FUNCTIONS}.get(tools.audience(user), FUNCTIONS)


def config():
    """(base_url, model, api_key) for the configured provider."""
    base, model, needs_key = PROVIDERS.get(settings.ASSISTANT_PROVIDER, PROVIDERS["custom"])
    base = (settings.ASSISTANT_BASE_URL or base).rstrip("/")
    model = settings.ASSISTANT_FREE_MODEL or model
    key = settings.ASSISTANT_API_KEY
    if not base or not model:
        raise AssistantUnavailable("المساعد مو مفعّل: حدد ASSISTANT_BASE_URL و ASSISTANT_FREE_MODEL في ملف .env.")
    if needs_key and not key:
        raise AssistantUnavailable("المساعد مو مفعّل: أضف ASSISTANT_API_KEY في ملف .env.")
    return base, model, key


def _post(url, payload, key):
    """POST JSON and return the decoded reply. Tests replace this."""
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=settings.ASSISTANT_TIMEOUT) as response:  # noqa: S310 — configured provider URL
        return json.loads(response.read())


def _call(base, model, key, messages, functions=None):
    payload = {"model": model, "messages": messages, "tools": functions or FUNCTIONS, "tool_choice": "auto", "max_tokens": 4000}
    try:
        return _post(f"{base}/chat/completions", payload, key)
    except urllib.error.HTTPError as error:
        detail = error.read()[:500].decode(errors="replace")
        log.warning("Free assistant HTTP %s: %s", error.code, detail)
        if error.code in (401, 403):
            raise AssistantUnavailable("المساعد مو مفعّل: مفتاح ASSISTANT_API_KEY ناقص أو غلط.") from error
        if error.code == 429:
            raise AssistantUnavailable("وصلنا حد الاستخدام المجاني للمساعد، جرّب بعد دقيقة.") from error
        if error.code in (500, 502, 503, 504):
            raise AssistantUnavailable("المساعد عليه ضغط الحين، جرّب بعد دقيقة.") from error
        if error.code == 404:
            raise AssistantUnavailable("اسم النموذج في ASSISTANT_FREE_MODEL مو موجود عند المزود.") from error
        raise AssistantUnavailable("صار خلل في المساعد، جرّب بعد شوي.") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        log.warning("Free assistant unreachable: %s", error)
        raise AssistantUnavailable("ما قدرنا نوصل للمساعد، تأكد من الاتصال وجرّب بعد شوي.") from error
    except ValueError as error:  # not JSON
        raise AssistantUnavailable("صار خلل في المساعد، جرّب بعد شوي.") from error


def _with_extra(clean, source):
    # Gemini puts its thought signature in extra_content; it must go back unchanged with the tool calls.
    if source.get("extra_content"):
        clean["extra_content"] = source["extra_content"]
    return clean


def _assistant_message(message):
    """Keep only the fields providers accept back (plus Gemini's extra_content)."""
    clean = _with_extra({"role": "assistant", "content": message.get("content") or ""}, message)
    if message.get("tool_calls"):
        clean["tool_calls"] = [
            _with_extra({"id": c["id"], "type": "function",
                         "function": {"name": c["function"]["name"], "arguments": c["function"].get("arguments") or "{}"}}, c)
            for c in message["tool_calls"]
        ]
    return clean


def _run_call(user, call):
    try:
        arguments = json.loads(call["function"].get("arguments") or "{}")
    except ValueError:
        return f"Invalid JSON arguments for {call['function']['name']}", True
    return tools.run(user, call["function"]["name"], arguments)


def ask(conversation, question):
    base, model, key = config()
    user = conversation.user
    history = list(conversation.history)
    history.append({"role": "user", "content": f"{_context_line(user)}\n\n{question}"})

    used = []
    cards = []
    for _ in range(MAX_TOOL_ROUNDS + 1):
        reply = _call(base, model, key, [{"role": "system", "content": system_for(user)}, *history], functions_for(user))
        try:
            message = reply["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as error:
            log.warning("Free assistant odd reply: %s", str(reply)[:300])
            raise AssistantUnavailable("صار خلل في المساعد، جرّب بعد شوي.") from error
        history.append(_assistant_message(message))
        calls = message.get("tool_calls") or []
        if not calls:
            break
        for call in calls:
            text, is_error = _run_call(user, call)
            used.append(call["function"]["name"])
            if not is_error:
                cards.extend(tools.cards_from(call["function"]["name"], text))
            history.append({"role": "tool", "tool_call_id": call["id"], "content": f"ERROR: {text}" if is_error else text})
    else:
        raise AssistantUnavailable("السؤال طوّل علي، جرّب تسأله بشكل أبسط.")

    answer = THINKING.sub("", history[-1].get("content") or "").strip() or "ما لقيت جواب واضح، جرّب تسأل بطريقة ثانية."
    conversation.history = history
    record(conversation, question, answer, used, cards)
    return answer
