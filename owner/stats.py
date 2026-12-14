"""Numbers for the stadium owner's area.

Money words, used the same way on every page:
- booking value (قيمة الحجوزات): price of confirmed bookings, whatever happened at the game;
- collected (المحصّل): bookings the owner recorded as paid. Only this counts as income;
- due (مستحق): confirmed bookings already played whose payment isn't recorded yet;
- lost (فاقد): confirmed bookings recorded as no-show.
Owners' data is small (one owner's stadiums), so most grouping happens in Python: simple and database-agnostic.
"""
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Max, Q, Sum
from django.utils import timezone

from bookings.models import Booking
from stadiums.models import WEEKDAYS, Stadium

ZERO = Decimal("0")
PAID = Booking.Attendance.PAID
NO_SHOW = Booking.Attendance.NO_SHOW
CONFIRMED = Booking.Status.CONFIRMED
WEEKDAY_ORDER = [d for d, _ in WEEKDAYS]  # Sunday first
WEEKDAY_NAMES = dict(WEEKDAYS)


def local_midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def month_start(day):
    return day.replace(day=1)


def next_month(day):
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


def percent(part, whole):
    return round(part * 100 / whole) if whole else 0


def change(current, previous):
    """Percent change, or None when there is nothing to compare with."""
    if not previous:
        return None
    return round((current - previous) * 100 / previous)


def with_heights(rows, key="value"):
    """Bar height (0-100) of each row relative to the biggest one."""
    peak = max((r[key] for r in rows), default=0) or 0
    for r in rows:
        r["height"] = round(r[key] * 100 / peak) if peak else 0
    return rows


def owner_bookings(owner, stadium=None):
    qs = Booking.objects.filter(stadium__owner=owner)
    return qs.filter(stadium=stadium) if stadium else qs


def summarize(bookings, now):
    """Totals for a list of bookings (already limited to a date range)."""
    s = {
        "value": ZERO, "collected": ZERO, "due": ZERO, "lost": ZERO, "upcoming_value": ZERO,
        "bookings": 0, "completed": 0, "due_count": 0, "no_show": 0, "upcoming": 0, "pending": 0,
        "cancelled": 0, "rejected": 0, "minutes": 0,
    }
    for b in bookings:
        if b.status == Booking.Status.CANCELLED:
            s["cancelled"] += 1
            continue
        if b.status == Booking.Status.REJECTED:
            s["rejected"] += 1
            continue
        if b.status == Booking.Status.PENDING:
            if b.start > now:
                s["pending"] += 1
                s["bookings"] += 1
            continue
        s["bookings"] += 1
        s["value"] += b.total_price
        s["minutes"] += b.minutes
        if b.end > now:
            s["upcoming"] += 1
            s["upcoming_value"] += b.total_price
        elif b.attendance == PAID:
            s["completed"] += 1
            s["collected"] += b.total_price
        elif b.attendance == NO_SHOW:
            s["no_show"] += 1
            s["lost"] += b.total_price
        else:
            s["due_count"] += 1
            s["due"] += b.total_price
    answered = s["bookings"] + s["cancelled"]
    s["cancel_rate"] = percent(s["cancelled"], answered)
    s["hours"] = round(s["minutes"] / 60, 1)
    return s


def bookings_between(qs, first_day, last_day):
    """Bookings whose game starts on a local date between first_day and last_day (inclusive)."""
    return list(
        qs.filter(start__gte=local_midnight(first_day), start__lt=local_midnight(last_day + timedelta(days=1)))
        .select_related("stadium", "player")
    )


def occupancy(stadiums, first_day, last_day, bookings):
    """Share of open time (working hours minus closures) held by confirmed or pending bookings."""
    open_minutes = booked_minutes = 0
    by_stadium = defaultdict(list)
    for b in bookings:
        if b.status in Booking.HOLDING:
            by_stadium[b.stadium_id].append(b)
    for stadium in stadiums:
        closures = list(stadium.closures.filter(
            start__lt=local_midnight(last_day + timedelta(days=2)), end__gt=local_midnight(first_day),
        ))
        day = first_day
        while day <= last_day:
            window = stadium.opening_window(day)
            if window:
                w_start, w_end = window
                minutes = (w_end - w_start).total_seconds() / 60
                for c in closures:
                    overlap = (min(w_end, c.end) - max(w_start, c.start)).total_seconds() / 60
                    minutes -= max(0, overlap)
                open_minutes += max(0, minutes)
                for b in by_stadium[stadium.pk]:
                    overlap = (min(w_end, b.end) - max(w_start, b.start)).total_seconds() / 60
                    booked_minutes += max(0, overlap)
            day += timedelta(days=1)
    return min(100, percent(booked_minutes, open_minutes))


def daily_rows(bookings, first_day, last_day):
    rows = {first_day + timedelta(days=i): {"day": first_day + timedelta(days=i), "value": ZERO, "count": 0}
            for i in range((last_day - first_day).days + 1)}
    for b in bookings:
        if b.status == CONFIRMED and b.attendance == PAID:
            day = timezone.localdate(b.start)
            if day in rows:
                rows[day]["value"] += b.total_price
                rows[day]["count"] += 1
    return with_heights(list(rows.values()))


def monthly_rows(qs, now, months=12):
    """Collected income per calendar month, oldest first, current month last."""
    first = month_start(timezone.localdate(now))
    starts = [first]
    for _ in range(months - 1):
        starts.insert(0, month_start(starts[0] - timedelta(days=1)))
    rows = {m: {"month": m, "value": ZERO, "count": 0, "current": m == first} for m in starts}
    for start, price in qs.paid().filter(start__gte=local_midnight(starts[0])).values_list("start", "total_price"):
        m = month_start(timezone.localdate(start))
        if m in rows:
            rows[m]["value"] += price
            rows[m]["count"] += 1
    return with_heights(list(rows.values()))


def weekday_rows(bookings):
    counts = defaultdict(int)
    for b in bookings:
        if b.status in Booking.HOLDING:
            counts[timezone.localtime(b.start).weekday()] += 1
    rows = [{"weekday": d, "name": WEEKDAY_NAMES[d], "value": counts[d]} for d in WEEKDAY_ORDER]
    with_heights(rows)
    top = max(rows, key=lambda r: r["value"])
    for r in rows:
        r["top"] = r["value"] and r is top
    return rows


def hour_rows(bookings, limit=6):
    """Which start hours brought in the most collected money."""
    totals = defaultdict(lambda: {"value": ZERO, "count": 0})
    for b in bookings:
        if b.status == CONFIRMED and b.attendance == PAID:
            hour = timezone.localtime(b.start).hour
            totals[hour]["value"] += b.total_price
            totals[hour]["count"] += 1
    rows = [{"hour": time(h), "value": v["value"], "count": v["count"]} for h, v in totals.items()]
    rows.sort(key=lambda r: r["value"], reverse=True)
    return with_heights(rows[:limit])


def overview(owner, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    first = month_start(today)
    last = next_month(first) - timedelta(days=1)
    qs = owner_bookings(owner)
    stadiums = list(Stadium.objects.filter(owner=owner).prefetch_related("working_hours"))

    month = bookings_between(qs, first, last)
    stats = summarize(month, now)
    # Same days of last month, so a half-finished month isn't compared with a full one.
    prev_first = month_start(first - timedelta(days=1))
    prev_last = min(prev_first + timedelta(days=today.day - 1), first - timedelta(days=1))
    prev = summarize(bookings_between(qs, prev_first, prev_last), now)
    so_far = summarize([b for b in month if timezone.localdate(b.start) <= today], now)
    stats["collected_change"] = change(so_far["collected"], prev["collected"])
    stats["occupancy"] = occupancy([s for s in stadiums if s.is_public], first, last, month)
    stats["due_all"] = qs.due(now).aggregate(t=Sum("total_price"), n=Count("id"))
    stats["upcoming_all"] = qs.active().filter(start__gt=now).count()

    recent = bookings_between(qs, today - timedelta(days=89), today)
    return {
        "today": today,
        "stats": stats,
        "days": daily_rows(month, first, last),
        "weekdays": weekday_rows(recent),
        "pending": qs.filter(status=Booking.Status.PENDING, start__gt=now).select_related("stadium", "player").order_by("start")[:8],
        "due": qs.due(now).select_related("stadium", "player").order_by("-start")[:8],
        "latest": qs.select_related("stadium", "player").order_by("-created_at")[:6],
        "counts": {
            "stadiums": len(stadiums),
            "live": sum(1 for s in stadiums if s.is_public),
            "pending": sum(1 for s in stadiums if s.status == Stadium.Status.PENDING),
        },
    }


def report(owner, first_day, last_day, stadium=None, now=None):
    now = now or timezone.now()
    qs = owner_bookings(owner, stadium)
    bookings = bookings_between(qs, first_day, last_day)
    stadiums = [stadium] if stadium else list(Stadium.objects.filter(owner=owner).prefetch_related("working_hours"))

    by_stadium = []
    for s in stadiums:
        row = summarize([b for b in bookings if b.stadium_id == s.pk], now)
        row["stadium"] = s
        by_stadium.append(row)
    totals = summarize(bookings, now)
    for row in by_stadium:
        row["share"] = percent(row["collected"], totals["collected"])
    by_stadium.sort(key=lambda r: r["collected"], reverse=True)

    days = (last_day - first_day).days + 1
    return {
        "totals": totals,
        "occupancy": occupancy([s for s in stadiums if s.is_public], first_day, last_day, bookings),
        "series": daily_rows(bookings, first_day, last_day) if days <= 62 else None,
        "months": monthly_rows(qs, now),
        "hours": hour_rows(bookings),
        "weekdays": weekday_rows(bookings),
        "by_stadium": by_stadium,
        "bookings": bookings,
    }


def customers(owner, q="", sort="spent"):
    qs = owner_bookings(owner)
    if q:
        qs = qs.filter(
            Q(player__first_name__icontains=q) | Q(player__last_name__icontains=q)
            | Q(player__phone__icontains=q) | Q(player__email__icontains=q)
        )
    rows = list(
        qs.values("player")
        .annotate(
            bookings=Count("id", filter=Q(status__in=Booking.HOLDING)),
            completed=Count("id", filter=Q(status=CONFIRMED, attendance=PAID)),
            spent=Sum("total_price", filter=Q(status=CONFIRMED, attendance=PAID)),
            no_shows=Count("id", filter=Q(status=CONFIRMED, attendance=NO_SHOW)),
            cancelled=Count("id", filter=Q(status=Booking.Status.CANCELLED)),
            last=Max("start"),
        )
    )
    from accounts.models import User

    users = User.objects.select_related("profile").in_bulk([r["player"] for r in rows])
    for r in rows:
        r["user"] = users[r["player"]]
        r["spent"] = r["spent"] or ZERO
    order = {"spent": lambda r: r["spent"], "bookings": lambda r: r["bookings"], "recent": lambda r: r["last"]}
    rows.sort(key=order.get(sort, order["spent"]), reverse=True)
    return rows
