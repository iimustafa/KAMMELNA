import io
import math
import shutil
import struct
import tempfile
import wave
from datetime import date, timedelta

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from accounts.models import User
from professionals.ai import Transcript
from professionals.models import CommentaryEvent, CommentaryTest, Kind, ProfessionalProfile
from professionals.storage import private_storage
from stadiums.tests import make_user

ADULT_DOB = date(1995, 3, 1)


def person(name, *, role=User.Role.PLAYER, dob=ADULT_DOB):
    user = make_user(name, role, first_name=name)
    user.profile.date_of_birth = dob
    user.profile.city = "الرياض"
    user.profile.save()
    return user


def minor(name):
    today = timezone.localdate()
    return person(name, dob=today.replace(year=today.year - 15))


def pro(user, kind=Kind.PHOTOGRAPHER, *, published=True, **extra):
    data = {"display_name": f"{user.username} pro", "city": "الرياض", "is_published": published, "contact_info": "0500000000"}
    data.update(extra)
    return ProfessionalProfile.objects.create(user=user, kind=kind, **data)


def image_upload(name="shot.jpg", fmt="JPEG", size=(800, 600), color=(30, 120, 60)):
    buf = io.BytesIO()
    image = Image.new("RGB", size, color)
    if fmt == "JPEG":
        exif = Image.Exif()
        exif[0x010F] = "SecretCam"  # Make
        image.save(buf, fmt, exif=exif)
    else:
        image.save(buf, fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type=f"image/{fmt.lower()}")


def wav_bytes(seconds=10.0, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        frames = bytearray()
        for i in range(int(seconds * rate)):
            loud = 0.6 if 4 <= i / rate <= 6 else 0.2  # louder around the goal
            frames += struct.pack("<h", int(loud * 32767 * math.sin(2 * math.pi * 220 * i / rate)))
        out.writeframes(bytes(frames))
    return buf.getvalue()


def audio_upload(seconds=10.0):
    return SimpleUploadedFile("take.wav", wav_bytes(seconds), content_type="audio/wav")


def commentary_test(*, duration=10.0, ready=True):
    test = CommentaryTest(kind=CommentaryTest.TestKind.GOAL, title="هدف الاختبار", video_duration=duration,
                          license_note="فيديو اختبار داخلي", pass_score=60, timeline_verified=ready, is_active=ready)
    test.video.save("clip.mp4", ContentFile(b"\x00\x00\x00\x18ftypmp42fake-video"), save=False)
    test.save()
    CommentaryEvent.objects.create(test=test, kind="goal", at_seconds=4.0, window_seconds=6, description="هدف بالرأس", is_key=True)
    CommentaryEvent.objects.create(test=test, kind="chance", at_seconds=1.0, window_seconds=3, description="تسديدة")
    return test


class FakeSTT:
    """A speech-to-text stand-in for tests (PRO_STT_PROVIDER takes a dotted path)."""
    words = [("تسديدة", 1.3), ("قوية", 1.8), ("هدف", 4.4), ("هدف", 4.9), ("رأسية", 5.5), ("رائعة", 6.0), ("في", 7.0), ("الشباك", 7.4)]

    def transcribe(self, path, mime="audio/webm", language="ar"):
        words = [{"word": w, "start": s, "end": s + 0.4} for w, s in self.words]
        return Transcript(text=" ".join(w for w, _ in self.words), duration=10.0, words=words,
                          segments=[{"start": 1.0, "end": 8.0, "text": "", "avg_logprob": -0.2, "no_speech_prob": 0.01}],
                          provider="fake")


@override_settings(ASSISTANT_ENABLED=False, PRO_ASSESS_IN_BACKGROUND=False, PRO_STT_PROVIDER="none")
class ProCase(TestCase):
    """Private files go to a temporary folder; no AI provider is reached."""

    def setUp(self):
        cache.clear()
        self._tmp = tempfile.mkdtemp()
        self._old = private_storage._location
        self._swap(self._tmp)
        self.addCleanup(self._restore)
        media = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        media.enable()
        self.addCleanup(media.disable)

    def _swap(self, location):
        private_storage._location = location
        for attr in ("base_location", "location"):
            private_storage.__dict__.pop(attr, None)

    def _restore(self):
        self._swap(self._old)
        shutil.rmtree(self._tmp, ignore_errors=True)

    def soon(self, days=3):
        return timezone.now() + timedelta(days=days)
