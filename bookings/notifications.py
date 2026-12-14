"""Short emails about bookings. Sending never blocks or breaks a booking action."""
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone
from django.utils.formats import date_format


def _when(booking):
    start = timezone.localtime(booking.start)
    return f"{date_format(start, 'l j F')}، {date_format(start, 'g:i A')}"


def _send(user, subject, body):
    if not user or not user.email:
        return
    send_mail(f"كملنا | {subject}", body, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True)


def _owner_wants(booking, field):
    # Read the current setting: the owner may have changed it since this booking object was loaded.
    from accounts.models import Profile

    wanted = Profile.objects.filter(user_id=booking.stadium.owner_id).values_list(field, flat=True).first()
    return wanted is None or wanted


def new_booking(booking):
    if not _owner_wants(booking, "notify_new_bookings"):
        return
    action = "ينتظر موافقتك" if booking.is_pending else "مؤكد"
    _send(
        booking.stadium.owner,
        f"حجز جديد {booking.reference}",
        f"{booking.player} حجز {booking.stadium} يوم {_when(booking)} بمبلغ {booking.total_price} ر.س.\nالحجز {action}.",
    )


def booking_cancelled(booking):
    if booking.cancelled_by == booking.player:
        if _owner_wants(booking, "notify_cancellations"):
            _send(booking.stadium.owner, f"انلغى الحجز {booking.reference}",
                  f"{booking.player} ألغى حجزه في {booking.stadium} يوم {_when(booking)}. الوقت صار فاضي.")
    else:
        reason = f"\nالسبب: {booking.cancel_reason}" if booking.cancel_reason else ""
        _send(booking.player, f"انلغى حجزك {booking.reference}",
              f"إدارة {booking.stadium} ألغت حجزك يوم {_when(booking)}.{reason}")


def booking_answered(booking):
    if booking.is_confirmed:
        _send(booking.player, f"تأكد حجزك {booking.reference}",
              f"{booking.stadium} قبل حجزك يوم {_when(booking)}. نشوفك بالملعب!")
    else:
        reason = f"\nالسبب: {booking.cancel_reason}" if booking.cancel_reason else ""
        _send(booking.player, f"ما انقبل حجزك {booking.reference}",
              f"{booking.stadium} ما قدر يقبل حجزك يوم {_when(booking)}.{reason}")
