"""Checking and preparing uploaded media, and serving private files.

Photos: the original is kept untouched (and never served publicly). Visitors get a resized preview without EXIF
(no GPS or camera data) and with a light watermark, plus a small thumbnail for grids.
Audio: the type is checked from the file's first bytes, not the name, and the length with ffprobe.
"""
import io
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.http import FileResponse, HttpResponse
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

log = logging.getLogger(__name__)

PHOTO_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
MAX_PIXELS = 60_000_000
PREVIEW_SIDE = 1600
THUMB_SIDE = 480
FONT = os.path.join(settings.BASE_DIR, "posters", "fonts", "IBMPlexSansArabic-SemiBold.ttf")


# ---------------------------------------------------------------- photos

def check_photo(upload):
    """Raise ValidationError unless the upload is a real JPEG, PNG or WebP within the limits."""
    limit = settings.PRO_PHOTO_MAX_MB * 1024 * 1024
    if upload.size > limit:
        raise ValidationError(f"«{upload.name}» أكبر من {settings.PRO_PHOTO_MAX_MB} ميقا.")
    try:
        upload.seek(0)
        with Image.open(upload) as image:
            fmt = image.format
            width, height = image.size
            image.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValidationError(f"«{upload.name}» مو صورة سليمة.") from error
    finally:
        upload.seek(0)
    if fmt not in PHOTO_FORMATS:
        raise ValidationError(f"«{upload.name}»: نقبل JPG و PNG و WebP بس.")
    if width * height > MAX_PIXELS:
        raise ValidationError(f"«{upload.name}» أبعادها كبيرة مرة.")
    return fmt


def _shape(text):
    try:
        import arabic_reshaper
        from bidi import get_display

        return get_display(arabic_reshaper.reshape(text))
    except Exception:  # noqa: BLE001 — a watermark must never break an upload
        return text


def _watermark(image, label):
    draw = ImageDraw.Draw(image, "RGBA")
    size = max(14, image.width // 45)
    try:
        font = ImageFont.truetype(FONT, size)
    except OSError:
        font = ImageFont.load_default()
    text = _shape(label)
    box = draw.textbbox((0, 0), text, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    pad = size // 2
    x, y = image.width - w - pad * 2, image.height - h - pad * 2
    draw.rectangle((x - pad, y - pad // 2, x + w + pad, y + h + pad), fill=(7, 6, 11, 110))
    draw.text((x, y - box[1]), text, font=font, fill=(255, 255, 255, 200))
    return image


def _resized(source, side, label=None):
    image = ImageOps.exif_transpose(source)  # honour the camera's rotation, then drop all metadata
    image = image.convert("RGB")
    image.thumbnail((side, side), Image.Resampling.LANCZOS)
    if label:
        image = _watermark(image, label)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=84, optimize=True, progressive=True)
    return ContentFile(out.getvalue())


def make_derivatives(item, label):
    """Create the watermarked preview and the thumbnail of a PortfolioItem from its original."""
    with item.original.open("rb") as handle, Image.open(handle) as source:
        source.load()
        item.preview.save("preview.jpg", _resized(source, PREVIEW_SIDE, label), save=False)
        item.thumb.save("thumb.jpg", _resized(source, THUMB_SIDE), save=False)
    item.save(update_fields=["preview", "thumb"])


# ---------------------------------------------------------------- audio

AUDIO_SIGNATURES = (
    (b"\x1a\x45\xdf\xa3", "audio/webm"),
    (b"OggS", "audio/ogg"),
    (b"ID3", "audio/mpeg"),
    (b"fLaC", "audio/flac"),
)


def sniff_audio(head):
    """The audio type from the first bytes, or None."""
    for signature, mime in AUDIO_SIGNATURES:
        if head.startswith(signature):
            return mime
    if head[4:8] == b"ftyp":
        return "audio/mp4"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav"
    if len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:
        return "audio/mpeg"
    return None


def probe_duration(path):
    """Seconds of audio according to ffprobe, or None when ffprobe isn't installed or can't read it."""
    if not shutil.which("ffprobe"):
        return None
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
            capture_output=True, timeout=30, check=False,
        )
        value = json.loads(result.stdout or b"{}").get("format", {}).get("duration")
        if value in (None, "N/A"):
            return _decoded_duration(path)
        return float(value)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _decoded_duration(path):
    """Browser recordings (webm) often have no duration in their header: decode to count it."""
    samples = decode_pcm(path)
    return None if samples is None else len(samples) / SAMPLE_RATE


def check_audio(upload):
    """Raise ValidationError unless the upload is a supported audio file within the size limit. Returns the MIME type."""
    limit = settings.PRO_AUDIO_MAX_MB * 1024 * 1024
    if upload.size > limit:
        raise ValidationError(f"التسجيل أكبر من {settings.PRO_AUDIO_MAX_MB} ميقا.")
    if upload.size < 1024:
        raise ValidationError("التسجيل فاضي أو قصير مرة.")
    upload.seek(0)
    head = upload.read(16)
    upload.seek(0)
    mime = sniff_audio(head)
    if not mime:
        raise ValidationError("نوع الملف مو مدعوم. سجّل من الصفحة أو ارفع ملف صوت (webm, ogg, m4a, mp3, wav).")
    return mime


SAMPLE_RATE = 16000


def decode_pcm(path):
    """Mono 16 kHz float samples via ffmpeg, or None when ffmpeg isn't available or the file can't be decoded."""
    if not shutil.which("ffmpeg"):
        return None
    import numpy as np

    try:
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"],
            capture_output=True, timeout=120, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    return np.frombuffer(result.stdout, dtype=np.int16).astype(np.float32) / 32768.0


# ---------------------------------------------------------------- serving private files

RANGE = re.compile(r"bytes=(\d*)-(\d*)$")


def serve(field, request, *, download_name=None, content_type=None):
    """Stream a private file, honouring HTTP Range (Safari needs it to play audio and video)."""
    path = field.path
    size = os.path.getsize(path)
    content_type = content_type or mimetypes.guess_type(path)[0] or "application/octet-stream"
    header = request.headers.get("Range", "")
    match = RANGE.match(header.strip()) if header else None
    if match and (match.group(1) or match.group(2)):
        if match.group(1):
            start = int(match.group(1))
            end = int(match.group(2)) if match.group(2) else size - 1
        else:  # last N bytes
            start, end = max(size - int(match.group(2)), 0), size - 1
        if start >= size or start > end:
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{size}"
            return response
        end = min(end, size - 1)
        with open(path, "rb") as handle:
            handle.seek(start)
            data = handle.read(end - start + 1)
        response = HttpResponse(data, status=206, content_type=content_type)
        response["Content-Range"] = f"bytes {start}-{end}/{size}"
        response["Content-Length"] = str(len(data))
    else:
        response = FileResponse(open(path, "rb"), content_type=content_type)  # noqa: SIM115 — FileResponse closes it
        response["Content-Length"] = str(size)
    response["Accept-Ranges"] = "bytes"
    response["Cache-Control"] = "private, max-age=300"
    response["X-Content-Type-Options"] = "nosniff"
    if download_name:
        response["Content-Disposition"] = f'attachment; filename="{download_name}"'
    return response
