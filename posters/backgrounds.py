"""Optional AI background pictures for posters.

Off by default (POSTER_IMAGE_PROVIDER=none): posters then use the built-in design background. When a provider is
set, it is asked only for a text-free background picture; every word, number and the QR code is still drawn by
render.py on top. Any failure (no key, timeout, bad reply) falls back to the design background: a poster is never
blocked by the image service.

"openai" here means the OpenAI-compatible images API (POST {base}/images/generations returning b64_json), which
several providers offer; set POSTER_IMAGE_BASE_URL and POSTER_IMAGE_MODEL for the one you use.
"""
import base64
import io
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from PIL import Image

log = logging.getLogger(__name__)

PROMPT = (
    "Abstract dark background for a football (soccer) event poster: night stadium atmosphere, soft violet and mint "
    "green light, subtle pitch lines, lots of empty dark space. No text, no letters, no numbers, no logos, no people's faces."
)


def enabled():
    return settings.POSTER_IMAGE_PROVIDER == "openai" and bool(settings.POSTER_IMAGE_API_KEY and settings.POSTER_IMAGE_BASE_URL)


def _post(url, payload, key):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {key}",
    })
    with urllib.request.urlopen(request, timeout=settings.POSTER_IMAGE_TIMEOUT) as response:  # noqa: S310 — configured URL
        return json.loads(response.read())


def ai_background(size):
    """A PIL image, or None (not configured, or the provider failed)."""
    if not enabled():
        return None
    width, height = size
    payload = {
        "model": settings.POSTER_IMAGE_MODEL, "prompt": PROMPT, "n": 1, "response_format": "b64_json",
        "size": "1024x1536" if height > width else "1024x1024",
    }
    try:
        reply = _post(settings.POSTER_IMAGE_BASE_URL.rstrip("/") + "/images/generations", payload, settings.POSTER_IMAGE_API_KEY)
        raw = base64.b64decode(reply["data"][0]["b64_json"])
        picture = Image.open(io.BytesIO(raw))
        picture.load()
        return picture
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
        log.warning("Poster background provider failed, using the design background: %s", error)
        return None
