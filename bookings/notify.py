"""Booking status messages. The player hears about every change to their booking in the app, by email and by
SMS; the owner gets an in-app note and (if they want) an email about new bookings and cancellations.
Sending never blocks or breaks a booking action.
"""
from decimal import Decimal

from django.utils import timezone
from django.utils.formats import date_format

from notifications.models import Notification
from notifications.services import notify, send_email


def _day(booking):
    return date_format(timezone.localtime(booking.start), "l j F")


def _time(booking):
    return date_format(timezone.localtime(booking.start), "g:i A").replace("AM", "ص").replace("PM", "م")


def _when(booking):
    return f"{_day(booking)}، الساعة {_time(booking)}"


def _money(booking):
    return f"{Decimal(str(booking.total_price)).normalize():f} ر.س"


def _details(booking):
    return [
        f"رقم الحجز: {booking.reference}",
        f"الملعب: {booking.stadium} — {booking.stadium.city}، {booking.stadium.district}",
        f"الموعد: {_when(booking)}",
        f"المبلغ: {_money(booking)} (تدفعه في الملعب)",
    ]


def _facts(booking, *extra):
    """The booking at a glance, for the notification center."""
    return [
        ("رقم الحجز", booking.reference),
        ("الملعب", booking.stadium),
        ("المكان", f"{booking.stadium.city}، {booking.stadium.district}"),
        ("الموعد", _when(booking)),
        ("المدة", f"{int((booking.end - booking.start).total_seconds() // 60)} دقيقة"),
        ("المبلغ", f"{_money(booking)} (يندفع في الملعب)"),
        ("الحالة", booking.get_status_display()),
        *extra,
    ]


def _owner_wants(booking, field):
    # Read the current setting: the owner may have changed it since this booking object was loaded.
    from accounts.models import Profile

    wanted = Profile.objects.filter(user_id=booking.stadium.owner_id).values_list(field, flat=True).first()
    return wanted is None or wanted


def _player(booking, title, lines, sms, action="شوف حجزك"):
    reason = ("السبب", booking.cancel_reason) if booking.is_cancelled else ("", "")
    notify(
        booking.player, Notification.Kind.BOOKING, title, lines[0], booking.get_absolute_url(),
        email=(f"{title} — {booking.reference}", lines, action), sms=sms,
        event=f"booking.{booking.status}", details=_facts(booking, reason),
    )


def _owner(booking, title, body):
    owner = booking.stadium.owner
    url = booking.get_absolute_url()
    notify(owner, Notification.Kind.STADIUM, title, body, url, event="stadium.booking",
           details=_facts(booking, ("اللاعب", booking.player), ("طريقة الحجز", "يحتاج موافقتك" if booking.is_pending else "مؤكد مباشرة")))
    return owner, url


# ---- Events ----

def new_booking(booking):
    if booking.is_pending:
        _player(booking, "طلبك وصل للملعب، باقي الموافقة ⏳", [
            f"طلبك عند {booking.stadium} يوم {_when(booking)}. أول ما يردّون بنعلمك يا كابتن.",
            *_details(booking),
            "الوقت محجوز لك لين يرد الملعب، وتقدر تسحب طلبك أي وقت قبل الموعد.",
        ], f"وصل طلب حجزك {booking.reference} في {booking.stadium} يوم {_when(booking)}. بانتظار موافقة الملعب.")
    else:
        _player(booking, "كفو! حجزك تأكد ✅", [
            f"الملعب لكم في {booking.stadium} يوم {_when(booking)}، جهّز حذاءك ولا تتأخر!",
            *_details(booking),
            f"لو تبي تلغي، الإلغاء متاح قبل الموعد بـ{booking.stadium.cancel_hours} ساعات.",
        ], f"تأكد حجزك {booking.reference} في {booking.stadium} يوم {_when(booking)}. المبلغ {_money(booking)}. نشوفك بالملعب!")

    action = "ينتظر موافقتك" if booking.is_pending else "مؤكد"
    title = "جاك طلب حجز جديد، فيه كابتن يبي ملعبك 🏟️" if booking.is_pending else "جاك حجز جديد يا بطل 🏟️"
    owner, url = _owner(booking, title, f"{booking.player} حجز {booking.stadium} يوم {_when(booking)} · {booking.reference}، والحجز {action}.")
    if _owner_wants(booking, "notify_new_bookings"):
        send_email(owner, f"حجز جديد {booking.reference}", [
            f"{booking.player} حجز {booking.stadium} يوم {_when(booking)} بمبلغ {_money(booking)}.",
            f"الحجز {action}.",
        ], url, "افتح الحجز")


def booking_cancelled(booking):
    if booking.cancelled_by_id == booking.player_id:
        _player(booking, "حصل خير، حجزك انلغى", [
            f"ألغيت حجزك في {booking.stadium} يوم {_when(booking)}، وما عليك ولا هللة.",
            f"رقم الحجز: {booking.reference}",
            "تبي وقت ثاني؟ الملاعب تنتظرك في تقسيمة.",
        ], f"انلغى حجزك {booking.reference} في {booking.stadium} يوم {_when(booking)}.", "احجز وقت ثاني")
        owner, url = _owner(booking, "أحد ألغى حجزه، الموعد صار فاضي", f"{booking.player} ألغى حجز {booking.reference} في {booking.stadium} يوم {_when(booking)}.")
        if _owner_wants(booking, "notify_cancellations"):
            send_email(owner, f"انلغى الحجز {booking.reference}", [
                f"{booking.player} ألغى حجزه في {booking.stadium} يوم {_when(booking)}. الوقت صار فاضي.",
            ], url, "افتح الحجز")
    else:
        reason = f"السبب: {booking.cancel_reason}" if booking.cancel_reason else "ما ذكروا سبب."
        _player(booking, "حصل خير، حجزك انلغى", [
            f"حقك علينا، إدارة {booking.stadium} ألغت حجزك يوم {_when(booking)}.",
            reason,
            f"رقم الحجز: {booking.reference}",
            "تقدر تحجز وقت ثاني أو ملعب ثاني من تقسيمة.",
        ], f"الملعب ألغى حجزك {booking.reference} يوم {_when(booking)}. {reason}", "شوف التفاصيل")


def booking_answered(booking):
    if booking.is_confirmed:
        _player(booking, "أبشر! الملعب وافق على حجزك 🏟️", [
            f"{booking.stadium} وافق والملعب لكم يوم {_when(booking)}. لا تتأخرون!",
            *_details(booking),
            f"لو تبي تلغي، الإلغاء متاح قبل الموعد بـ{booking.stadium.cancel_hours} ساعات.",
        ], f"انقبل حجزك {booking.reference} في {booking.stadium} يوم {_when(booking)}. نشوفك بالملعب!")
    else:
        reason = f"السبب: {booking.cancel_reason}" if booking.cancel_reason else "ما ذكروا سبب."
        _player(booking, "يا خسارة! الملعب ما وافق على طلبك", [
            f"ما ضبطت هالمرة، {booking.stadium} ما قدر يقبل طلبك يوم {_when(booking)}.",
            reason,
            "جرّب وقت ثاني أو ملعب ثاني، أكيد بتلقى اللي يناسبك.",
        ], f"ما انقبل طلب حجزك {booking.reference} في {booking.stadium}. {reason}", "دوّر وقت ثاني")


def attendance_recorded(booking):
    if booking.is_paid:
        _player(booking, "يعطيك العافية يا كابتن، نورت الملعب 🙌", [
            f"سجّل {booking.stadium} حضورك ودفعك لحجز {_when(booking)}. الحجز الحين مكتمل.",
            "وش رايك بالملعب؟ قيّمه بدقيقة وساعد اللاعبين يختارون.",
        ], f"اكتمل حجزك {booking.reference} في {booking.stadium}. شكرًا لك! قيّم الملعب من تقسيمة.", "قيّم الملعب")
    else:
        _player(booking, "الملعب سجّلك غايب", [
            f"سجّل {booking.stadium} إنك ما حضرت حجز {_when(booking)}.",
            "لو صار خطأ، تواصل مع الملعب. الغياب المتكرر يأثر على معدل حضورك في جواز اللاعب.",
        ], f"سجّل {booking.stadium} غيابك عن حجز {booking.reference}. لو فيه خطأ تواصل مع الملعب.", "شوف التفاصيل")
