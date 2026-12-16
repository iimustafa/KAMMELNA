"""Booking rules live here so views, admin and tests all go through the same checks."""
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from stadiums.models import Stadium

from notifications import routing

from . import notify as notifications
from .models import Booking, Review


class BookingError(Exception):
    pass


def booking_window_end(now=None):
    now = now or timezone.now()
    return timezone.localdate(now) + timedelta(days=settings.BOOKING_WINDOW_DAYS)


def find_slot_range(stadium, day, start, slot_count, now=None):
    """Return (start, end, price) for slot_count consecutive free slots starting at start on an opening day."""
    if not stadium.min_slots <= slot_count <= settings.BOOKING_MAX_SLOTS:
        if slot_count < stadium.min_slots:
            raise BookingError(f"أقل مدة للحجز في هالملعب {stadium.get_min_slots_display()}.")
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
    if any(s["closed"] for s in chosen):
        raise BookingError("الملعب مقفل في هالوقت، اختر وقت ثاني.")
    if any(s["taken"] for s in chosen):
        raise BookingError("فيه حجز ثاني في هالوقت، اختر وقت فاضي.")
    return chosen[0]["start"], chosen[-1]["end"], sum(s["price"] for s in chosen)


def validate_day(day, now=None):
    today = timezone.localdate(now or timezone.now())
    # Yesterday is allowed only for after-midnight slots of an overnight window; find_slot_range rejects past slots.
    if day < today - timedelta(days=1):
        raise BookingError("ما تقدر تحجز بتاريخ فات.")
    if day > booking_window_end(now):
        raise BookingError(f"الحجز متاح لـ {settings.BOOKING_WINDOW_DAYS} يوم قدام بس.")


def create_booking(*, player, stadium, day, start, slot_count, note="", now=None):
    now = now or timezone.now()
    if player.is_stadium_owner:
        raise BookingError("حساب مالك الملعب للإدارة بس. عشان تحجز كلاعب سجّل بحساب لاعب.")
    if player.is_organizer:
        raise BookingError("حساب المنظم لإدارة البطولات، ما يحجز ملاعب. الحجز من حساب لاعب.")
    if player.is_provider:
        raise BookingError("حساب مقدم الخدمة لعرض خدماتك، ما يحجز ملاعب. الحجز من حساب لاعب.")
    if player.is_scout:
        raise BookingError("حساب الكشّاف لاكتشاف المواهب بس. عشان تحجز كلاعب سجّل بحساب لاعب.")
    if not stadium.is_public:
        raise BookingError("هالملعب ما يستقبل حجوزات حاليًا.")
    validate_day(day, now)

    with transaction.atomic():
        # Lock the stadium row so two people can't grab the same slot at once (row lock on PostgreSQL;
        # SQLite serialises writes, and the unique constraint below catches the rest).
        stadium = Stadium.objects.select_for_update().get(pk=stadium.pk)
        start, end, price = find_slot_range(stadium, day, start, slot_count, now=now)

        if Booking.objects.active().filter(stadium=stadium).overlapping(start, end).exists():
            raise BookingError("فيه حجز ثاني في هالوقت، اختر وقت فاضي.")
        clash = Booking.objects.active().filter(player=player).overlapping(start, end).select_related("stadium").first()
        if clash:
            raise BookingError(f"عندك حجز ثاني بنفس الوقت في {clash.stadium} ({clash.reference}).")

        pending = stadium.requires_approval
        try:
            booking = Booking.objects.create(
                stadium=stadium, player=player, start=start, end=end, total_price=price, note=note.strip(),
                status=Booking.Status.PENDING if pending else Booking.Status.CONFIRMED,
                confirmed_at=None if pending else now,
            )
        except IntegrityError:
            raise BookingError("أحد سبقك على هالوقت، اختر وقت ثاني.")
    transaction.on_commit(lambda: notifications.new_booking(booking))
    return booking


def _close_match(booking):
    # An open match lives on its booking: when the booking goes, the match is called off.
    from matches.services import booking_gone

    booking_gone(booking)


def cancel_booking(booking, *, by, reason="", now=None):
    now = now or timezone.now()
    if not booking.can_cancel(by, now=now):
        if booking.is_cancelled:
            raise BookingError("الحجز ملغي من قبل.")
        if booking.start <= now:
            raise BookingError("ما تقدر تلغي حجز بدأ أو خلص.")
        raise BookingError(
            f"الإلغاء متاح قبل الموعد بـ {booking.stadium.cancel_hours} ساعات على الأقل. تواصل مع الملعب."
        )
    booking.status = Booking.Status.CANCELLED
    booking.cancelled_at = now
    booking.cancelled_by = by
    booking.cancel_reason = reason.strip()
    booking.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancel_reason"])
    notifications.booking_cancelled(booking)
    _close_match(booking)
    return booking


def accept_booking(booking, *, by, now=None):
    now = now or timezone.now()
    if not booking.can_answer(by, now=now):
        raise BookingError("ما تقدر تقبل هالحجز: مو بانتظار الموافقة أو وقته بدأ.")
    booking.status = Booking.Status.CONFIRMED
    booking.confirmed_at = now
    booking.save(update_fields=["status", "confirmed_at"])
    notifications.booking_answered(booking)
    return booking


def reject_booking(booking, *, by, reason="", now=None):
    now = now or timezone.now()
    if not booking.can_answer(by, now=now):
        raise BookingError("ما تقدر ترفض هالحجز: مو بانتظار الموافقة أو وقته بدأ.")
    booking.status = Booking.Status.REJECTED
    booking.cancelled_at = now
    booking.cancelled_by = by
    booking.cancel_reason = reason.strip()
    booking.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancel_reason"])
    notifications.booking_answered(booking)
    _close_match(booking)
    return booking


def record_attendance(booking, *, by, attendance, now=None):
    """The owner records what happened: the player came and paid, or didn't show up. Can be corrected later."""
    now = now or timezone.now()
    if attendance not in Booking.Attendance.values:
        raise BookingError("اختر: حضر ودفع، أو ما حضر.")
    if not booking.can_record(by, now=now):
        raise BookingError("تسجيل الدفع يكون لحجز مؤكد بعد ما يبدأ وقته.")
    booking.attendance = attendance
    booking.recorded_at = now
    booking.save(update_fields=["attendance", "recorded_at"])
    notifications.attendance_recorded(booking)
    return booking


def add_review(booking, *, by, overall, cleanliness, pitch, facilities, comment=""):
    if not booking.can_review(by):
        raise BookingError("التقييم متاح لصاحب الحجز بعد ما يلعب، ومرة وحدة بس.")
    review = Review.objects.create(
        booking=booking, stadium=booking.stadium, player=by, overall=overall, cleanliness=cleanliness,
        pitch=pitch, facilities=facilities, comment=comment.strip(),
    )
    routing.stadium_reviewed(review)
    return review


def reply_review(review, *, by, text, now=None):
    if not (by.is_staff or by.is_superuser or by == review.stadium.owner):
        raise BookingError("الرد على التقييم لمالك الملعب بس.")
    review.reply = text.strip()
    review.replied_at = (now or timezone.now()) if review.reply else None
    review.save(update_fields=["reply", "replied_at"])
    return review
