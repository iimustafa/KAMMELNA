from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.permissions import role_required
from bookings.models import Booking

from .forms import PhotoForm, StadiumFilterForm, StadiumForm, WorkingHoursFormSet
from .models import PitchSize, Stadium, StadiumPhoto, create_default_hours

PAGE_SIZE = 9
owner_required = role_required(User.Role.STADIUM_OWNER)


def date_choices(days=None):
    today = timezone.localdate()
    days = days or 14
    return [today + timedelta(days=i) for i in range(days)]


def stadium_list(request):
    form = StadiumFilterForm(request.GET or None)
    stadiums = Stadium.objects.public().prefetch_related("working_hours")
    day = None
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            q = data["q"].strip()
            stadiums = stadiums.filter(Q(name__icontains=q) | Q(district__icontains=q) | Q(description__icontains=q))
        for field in ("city", "size", "surface"):
            if data[field]:
                stadiums = stadiums.filter(**{field: data[field]})
        if data["max_price"] is not None:
            stadiums = stadiums.filter(price_per_hour__lte=data["max_price"])
        if data["lighting"]:
            stadiums = stadiums.filter(has_lighting=True)
        if data["parking"]:
            stadiums = stadiums.filter(has_parking=True)
        stadiums = stadiums.order_by({
            "price": "price_per_hour", "-price": "-price_per_hour", "name": "name",
        }.get(data["sort"], "-created_at"))
        day = data["date"]

    if day:
        # Availability depends on hours and bookings, so it's checked per stadium in Python.
        stadiums = [s for s in stadiums if s.has_free_slot(day)]

    page = Paginator(stadiums, PAGE_SIZE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "stadiums/list.html", {
        "form": form,
        "page": page,
        "query": query.urlencode(),
        "day": day,
        "active_filters": form.active_count(),
    })


def stadium_detail(request, pk):
    stadium = get_object_or_404(
        Stadium.objects.visible_to(request.user).select_related("owner").prefetch_related("working_hours", "photos"), pk=pk,
    )
    days = date_choices(min(14, settings.BOOKING_WINDOW_DAYS + 1))
    day = parse_date(request.GET.get("date") or "") or days[0]
    if day not in days:
        day = days[0]
    slots = stadium.slots_for(day)
    hours = sorted(stadium.working_hours.all(), key=lambda h: (h.weekday + 1) % 7)
    return render(request, "stadiums/detail.html", {
        "stadium": stadium,
        "days": days,
        "day": day,
        "slots": slots,
        "free_count": sum(1 for s in slots if s["available"]),
        "hours": hours,
        "is_owner": request.user == stadium.owner,
        "max_slots": settings.BOOKING_MAX_SLOTS,
        "cancel_hours": settings.BOOKING_CANCEL_HOURS,
    })


# ---- Owner area --------------------------------------------------------

def owned_stadium(request, pk):
    stadium = get_object_or_404(Stadium, pk=pk)
    if stadium.owner != request.user and not (request.user.is_staff or request.user.is_superuser):
        raise PermissionDenied("هالملعب مو لك.")
    return stadium


@owner_required
def my_stadiums(request):
    now = timezone.now()
    today = timezone.localdate()
    stadiums = (
        Stadium.objects.filter(owner=request.user)
        .annotate(
            upcoming=Count("bookings", filter=Q(bookings__status=Booking.Status.CONFIRMED, bookings__end__gt=now)),
            revenue=Sum("bookings__total_price", filter=Q(bookings__status=Booking.Status.CONFIRMED, bookings__end__lte=now)),
        )
        .order_by("-created_at")
    )
    owner_bookings = Booking.objects.active().filter(stadium__owner=request.user).select_related("stadium", "player")
    today_bookings = owner_bookings.filter(start__date=today).order_by("start")
    next_bookings = owner_bookings.filter(start__gt=now).order_by("start")[:8]
    return render(request, "stadiums/mine.html", {
        "stadiums": stadiums,
        "today_bookings": today_bookings,
        "next_bookings": next_bookings,
        "stats": {
            "stadiums": len(stadiums),
            "live": sum(1 for s in stadiums if s.is_public),
            "upcoming": owner_bookings.filter(end__gt=now).count(),
            "revenue": owner_bookings.filter(end__lte=now).aggregate(t=Sum("total_price"))["t"] or 0,
        },
    })


@owner_required
def stadium_create(request):
    form = StadiumForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            stadium = form.save(commit=False)
            stadium.owner = request.user
            if request.user.is_staff or request.user.is_superuser:
                stadium.status = Stadium.Status.APPROVED
            stadium.save()
            create_default_hours(stadium)
        messages.success(request, "تمام، أضفنا ملعبك. ضبط أوقات العمل، وبيظهر للاعبين بعد ما نراجعه.")
        return redirect("stadiums:hours", pk=stadium.pk)
    return render(request, "stadiums/form.html", {"form": form, "is_new": True})


@owner_required
def stadium_edit(request, pk):
    stadium = owned_stadium(request, pk)
    form = StadiumForm(request.POST or None, request.FILES or None, instance=stadium)
    if request.method == "POST" and form.is_valid():
        stadium = form.save(commit=False)
        if stadium.status == Stadium.Status.REJECTED:
            stadium.status = Stadium.Status.PENDING
            stadium.review_note = ""
        stadium.save()
        messages.success(request, "انحفظت بيانات الملعب.")
        return redirect("stadiums:mine")
    return render(request, "stadiums/form.html", {"form": form, "stadium": stadium, "is_new": False})


@owner_required
def stadium_hours(request, pk):
    stadium = owned_stadium(request, pk)
    create_default_hours(stadium)
    queryset = stadium.working_hours.all()
    formset = WorkingHoursFormSet(request.POST or None, queryset=queryset)
    if request.method == "POST" and formset.is_valid():
        formset.save()
        messages.success(request, "انحفظت أوقات العمل.")
        return redirect("stadiums:mine")
    forms = sorted(formset.forms, key=lambda f: (f.instance.weekday + 1) % 7)
    return render(request, "stadiums/hours.html", {"stadium": stadium, "formset": formset, "forms": forms})


@owner_required
def stadium_photos(request, pk):
    stadium = owned_stadium(request, pk)
    form = PhotoForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        if stadium.photos.count() >= 10:
            messages.error(request, "وصلت الحد: ١٠ صور للملعب.")
        else:
            photo = form.save(commit=False)
            photo.stadium = stadium
            photo.save()
            messages.success(request, "انضافت الصورة.")
        return redirect("stadiums:photos", pk=stadium.pk)
    return render(request, "stadiums/photos.html", {"stadium": stadium, "form": form, "photos": stadium.photos.all()})


@owner_required
@require_POST
def photo_delete(request, pk, photo_pk):
    stadium = owned_stadium(request, pk)
    photo = get_object_or_404(StadiumPhoto, pk=photo_pk, stadium=stadium)
    photo.image.delete(save=False)
    photo.delete()
    messages.info(request, "انحذفت الصورة.")
    return redirect("stadiums:photos", pk=stadium.pk)


@owner_required
@require_POST
def stadium_toggle(request, pk):
    stadium = owned_stadium(request, pk)
    stadium.is_active = not stadium.is_active
    stadium.save(update_fields=["is_active", "updated_at"])
    if stadium.is_active:
        messages.success(request, f"{stadium} صار يستقبل حجوزات.")
    else:
        messages.info(request, f"وقّفنا الحجوزات الجديدة في {stadium}. الحجوزات الحالية باقية.")
    return redirect("stadiums:mine")


@owner_required
def stadium_bookings(request, pk):
    stadium = owned_stadium(request, pk)
    show = request.GET.get("show", "upcoming")
    bookings = stadium.bookings.select_related("player")
    now = timezone.now()
    if show == "past":
        bookings = bookings.filter(status=Booking.Status.CONFIRMED, end__lte=now).order_by("-start")
    elif show == "cancelled":
        bookings = bookings.filter(status=Booking.Status.CANCELLED).order_by("-start")
    else:
        show = "upcoming"
        bookings = bookings.filter(status=Booking.Status.CONFIRMED, end__gt=now).order_by("start")
    page = Paginator(bookings, 20).get_page(request.GET.get("page"))
    return render(request, "stadiums/bookings.html", {"stadium": stadium, "page": page, "show": show})


def home(request):
    today = timezone.localdate()
    return render(request, "home.html", {
        "featured": Stadium.objects.public().order_by("-created_at")[:3],
        "finder_days": [(today, "اليوم"), (today + timedelta(days=1), "بكرة")] + [
            (today + timedelta(days=i), None) for i in range(2, 7)
        ],
        "cities": Stadium.objects.public().order_by("city").values_list("city", flat=True).distinct(),
        "sizes": PitchSize.choices,
    })
