"""Booking rules live here so views, admin and tests all go through the same checks."""
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from stadiums.models import Stadium

from .models import Booking


class BookingError(Exception):
    pass


def booking_window_end(now=None):
    now = now or timezone.now()
    return timezone.localdate(now) + timedelta(days=settings.BOOKING_WINDOW_DAYS)


def find_slot_range(stadium, day, start, slot_count, now=None):
    """Return (start, end) for slot_count consecutive free slots starting at start on a given opening day."""
    if not 1 <= slot_count <= settings.BOOKING_MAX_SLOTS:
        raise BookingError(f"تقدر تحجز من فترة وحدة إلى {settings.BOOKING_MAX_SLOTS} فترات متتالية.")
    slots = stadium.slots_for(day, now=now)
    if not slots:
        raise BookingError("الملعب مقفل في هاليوم.")
    index = next((i for i, s in enumerate(slots) if s["start"] == start), None)
    if index is None:
        raise BookingError("هالوقت مو من أوقات الملعب، اختر من الأوقات المعروضة.")
    chosen = slots[index:index + slot_count]
    if len(chosen) < slot_count:
        raise BookingError("المدة اللي اخترتها تتعدى وقت قفل الملعب.")
    if any(s["past"] for s in chosen):
        raise BookingError("هالوقت فات، اختر وقت جاي.")
    if any(s["taken"] for s in chosen):
        raise BookingError("فيه حجز ثاني في هالوقت، اختر وقت فاضي.")
    return chosen[0]["start"], chosen[-1]["end"]


def validate_day(day, now=None):
    today = timezone.localdate(now or timezone.now())
    # Yesterday is allowed only for after-midnight slots of an overnight window; find_slot_range rejects past slots.
    if day < today - timedelta(days=1):
        raise BookingError("ما تقدر تحجز بتاريخ فات.")
    if day > booking_window_end(now):
        raise BookingError(f"الحجز متاح لـ {settings.BOOKING_WINDOW_DAYS} يوم قدام بس.")


def create_booking(*, player, stadium, day, start, slot_count, note="", now=None):
    now = now or timezone.now()
    if not stadium.is_public:
        raise BookingError("هالملعب ما يستقبل حجوزات حاليًا.")
    validate_day(day, now)

    with transaction.atomic():
        # Lock the stadium row so two people can't grab the same slot at once (row lock on PostgreSQL;
        # SQLite serialises writes, and the unique constraint below catches the rest).
        stadium = Stadium.objects.select_for_update().get(pk=stadium.pk)
        start, end = find_slot_range(stadium, day, start, slot_count, now=now)

        if Booking.objects.active().filter(stadium=stadium).overlapping(start, end).exists():
            raise BookingError("فيه حجز ثاني في هالوقت، اختر وقت فاضي.")
        clash = Booking.objects.active().filter(player=player).overlapping(start, end).select_related("stadium").first()
        if clash:
            raise BookingError(f"عندك حجز ثاني بنفس الوقت في {clash.stadium} ({clash.reference}).")

        minutes = int((end - start).total_seconds() // 60)
        try:
            return Booking.objects.create(
                stadium=stadium, player=player, start=start, end=end,
                total_price=stadium.price_for(minutes), note=note.strip(),
            )
        except IntegrityError:
            raise BookingError("أحد سبقك على هالوقت، اختر وقت ثاني.")


def cancel_booking(booking, *, by, reason="", now=None):
    now = now or timezone.now()
    if not booking.can_cancel(by, now=now):
        if booking.is_cancelled:
            raise BookingError("الحجز ملغي من قبل.")
        if booking.start <= now:
            raise BookingError("ما تقدر تلغي حجز بدأ أو خلص.")
        raise BookingError(
            f"الإلغاء متاح قبل الموعد بـ {settings.BOOKING_CANCEL_HOURS} ساعات على الأقل. تواصل مع الملعب."
        )
    booking.status = Booking.Status.CANCELLED
    booking.cancelled_at = now
    booking.cancelled_by = by
    booking.cancel_reason = reason.strip()
    booking.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancel_reason"])
    return booking
