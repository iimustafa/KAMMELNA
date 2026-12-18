from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_POST

from matches.models import Match
from stadiums.models import Stadium

from .forms import ReviewForm
from .models import Booking
from .services import BookingError, add_review, cancel_booking, create_booking, find_slot_range, validate_day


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
    if request.user.is_stadium_owner:
        messages.info(request, "حساب مالك الملعب للإدارة بس. عشان تحجز كلاعب سجّل بحساب لاعب.")
        return redirect(stadium)
    if request.user.is_organizer:
        messages.info(request, "حساب المنظم لإدارة البطولات، ما يحجز ملاعب. الحجز من حساب لاعب.")
        return redirect(stadium)
    if request.user.is_provider:
        messages.info(request, "حساب مقدم الخدمة لعرض خدماتك، ما يحجز ملاعب. الحجز من حساب لاعب.")
        return redirect(stadium)
    if request.user.is_scout:
        messages.info(request, "حساب الكشّاف لاكتشاف المواهب بس. عشان تحجز كلاعب سجّل بحساب لاعب.")
        return redirect(stadium)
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
            if booking.is_pending:
                messages.success(request, f"وصل طلبك للملعب! رقم الحجز {booking.reference}. بنعلمك أول ما يرد.")
            else:
                messages.success(request, f"تم الحجز! رقم حجزك {booking.reference}. نشوفك بالملعب.")
            return redirect(booking)
        start, end, total = find_slot_range(stadium, day, start, slot_count)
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
        "total": total,
        "cancel_hours": stadium.cancel_hours,
        "back": back,
    })


@login_required
def my_bookings(request):
    if request.user.is_stadium_owner:
        # Owners follow bookings of their stadiums from the dashboard, not a player's list.
        return redirect("owner:overview")
    if request.user.has_own_desk:
        return redirect("player:home")
    show = request.GET.get("show", "upcoming")
    now = timezone.now()
    bookings = Booking.objects.filter(player=request.user).select_related("stadium")
    lists = {
        "upcoming": bookings.filter(status__in=Booking.HOLDING, end__gt=now).order_by("start"),
        "past": bookings.filter(status=Booking.Status.CONFIRMED, end__lte=now).order_by("-start"),
        "cancelled": bookings.filter(
            Q(status__in=[Booking.Status.CANCELLED, Booking.Status.REJECTED])
            | Q(status=Booking.Status.PENDING, start__lte=now)
        ).order_by("-start"),
    }
    counts = {key: qs.count() for key, qs in lists.items()}
    if show not in lists:
        show = "upcoming"
    bookings = lists[show].select_related("review")
    page = Paginator(bookings, 10).get_page(request.GET.get("page"))
    return render(request, "bookings/mine.html", {"section": "bookings", "page": page, "show": show, "counts": counts})


@login_required
def booking_detail(request, reference):
    booking = get_object_or_404(Booking.objects.select_related("stadium", "stadium__owner", "player", "cancelled_by"), reference=reference)
    if not booking.can_view(request.user):
        raise PermissionDenied("هالحجز مو لك.")
    user = request.user
    return render(request, "bookings/detail.html", {
        "booking": booking,
        "review": getattr(booking, "review", None),
        "can_cancel": booking.can_cancel(user),
        "can_answer": booking.can_answer(user),
        "can_record": booking.can_record(user),
        "review_form": ReviewForm() if booking.can_review(user) else None,
        "is_owner_view": user != booking.player,
        "cancel_hours": booking.stadium.cancel_hours,
        "match": Match.objects.with_counts().filter(booking=booking).first(),
    })


@login_required
@require_POST
def booking_review(request, reference):
    booking = get_object_or_404(Booking.objects.select_related("stadium"), reference=reference, player=request.user)
    form = ReviewForm(request.POST)
    if form.is_valid():
        try:
            add_review(booking, by=request.user, **form.cleaned_data)
        except BookingError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "شكرًا على تقييمك! يساعد اللاعبين والملعب.")
        return redirect(booking)
    return render(request, "bookings/detail.html", {
        "booking": booking, "review_form": form, "is_owner_view": False, "cancel_hours": booking.stadium.cancel_hours,
    }, status=400)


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
