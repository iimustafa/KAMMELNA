from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_POST

from stadiums.models import Stadium

from .models import Booking
from .services import BookingError, cancel_booking, create_booking, find_slot_range, validate_day


def parse_request(stadium, data):
    """Read day, start and slot count from GET or POST data. Raises BookingError on bad input."""
    day = parse_date(data.get("date") or "")
    start = parse_datetime(data.get("start") or "")
    try:
        slot_count = int(data.get("slots") or 1)
    except ValueError:
        slot_count = 0
    if day is None or start is None:
        raise BookingError("اختر يوم ووقت من جدول الملعب.")
    if timezone.is_naive(start):
        start = timezone.make_aware(start)
    return day, start, slot_count


@login_required
def booking_new(request, stadium_pk):
    """GET shows a summary to confirm; POST creates the booking."""
    stadium = get_object_or_404(Stadium.objects.public().prefetch_related("working_hours"), pk=stadium_pk)
    data = request.POST if request.method == "POST" else request.GET
    back = f"{stadium.get_absolute_url()}?date={data.get('date', '')}"
    try:
        day, start, slot_count = parse_request(stadium, data)
        validate_day(day)
        if request.method == "POST":
            booking = create_booking(
                player=request.user, stadium=stadium, day=day, start=start, slot_count=slot_count,
                note=request.POST.get("note", "")[:250],
            )
            messages.success(request, f"تم الحجز! رقم حجزك {booking.reference}. نشوفك بالملعب.")
            return redirect(booking)
        start, end = find_slot_range(stadium, day, start, slot_count)
    except BookingError as error:
        messages.error(request, str(error))
        return redirect(back)

    minutes = int((end - start).total_seconds() // 60)
    return render(request, "bookings/confirm.html", {
        "stadium": stadium,
        "day": day,
        "start": start,
        "end": end,
        "slots": slot_count,
        "minutes": minutes,
        "total": stadium.price_for(minutes),
        "cancel_hours": settings.BOOKING_CANCEL_HOURS,
        "back": back,
    })


@login_required
def my_bookings(request):
    show = request.GET.get("show", "upcoming")
    now = timezone.now()
    bookings = Booking.objects.filter(player=request.user).select_related("stadium")
    counts = {
        "upcoming": bookings.filter(status=Booking.Status.CONFIRMED, end__gt=now).count(),
        "past": bookings.filter(status=Booking.Status.CONFIRMED, end__lte=now).count(),
        "cancelled": bookings.filter(status=Booking.Status.CANCELLED).count(),
    }
    if show == "past":
        bookings = bookings.filter(status=Booking.Status.CONFIRMED, end__lte=now).order_by("-start")
    elif show == "cancelled":
        bookings = bookings.filter(status=Booking.Status.CANCELLED).order_by("-cancelled_at")
    else:
        show = "upcoming"
        bookings = bookings.filter(status=Booking.Status.CONFIRMED, end__gt=now).order_by("start")
    page = Paginator(bookings, 10).get_page(request.GET.get("page"))
    return render(request, "bookings/mine.html", {"page": page, "show": show, "counts": counts})


@login_required
def booking_detail(request, reference):
    booking = get_object_or_404(Booking.objects.select_related("stadium", "stadium__owner", "player", "cancelled_by"), reference=reference)
    if not booking.can_view(request.user):
        raise PermissionDenied("هالحجز مو لك.")
    return render(request, "bookings/detail.html", {
        "booking": booking,
        "can_cancel": booking.can_cancel(request.user),
        "is_owner_view": request.user != booking.player,
        "cancel_hours": settings.BOOKING_CANCEL_HOURS,
    })


@login_required
@require_POST
def booking_cancel(request, reference):
    booking = get_object_or_404(Booking.objects.select_related("stadium", "stadium__owner"), reference=reference)
    if not booking.can_view(request.user):
        raise PermissionDenied("هالحجز مو لك.")
    reason = request.POST.get("reason", "")[:250]
    if request.user != booking.player and not reason.strip():
        messages.error(request, "اكتب سبب الإلغاء عشان يوصل لصاحب الحجز.")
        return redirect(booking)
    try:
        cancel_booking(booking, by=request.user, reason=reason)
    except BookingError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"انلغى الحجز {booking.reference}.")
    return redirect(booking)
