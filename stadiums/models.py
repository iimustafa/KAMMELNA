from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import SAUDI_CITIES


class PitchSize(models.TextChoices):
    FIVE = "5", "خماسي"
    SIX = "6", "سداسي"
    SEVEN = "7", "سباعي"
    EIGHT = "8", "ثماني"
    ELEVEN = "11", "ملعب كامل"


class Surface(models.TextChoices):
    ARTIFICIAL = "artificial", "عشب صناعي"
    NATURAL = "natural", "عشب طبيعي"
    INDOOR = "indoor", "صالة مغطاة"


# Saudi week: Sunday first. Python weekday(): Monday=0 … Sunday=6.
WEEKEND = (4, 5)  # Friday, Saturday
WEEKDAYS = [
    (6, "الأحد"), (0, "الاثنين"), (1, "الثلاثاء"), (2, "الأربعاء"),
    (3, "الخميس"), (4, "الجمعة"), (5, "السبت"),
]


def default_cancel_hours():
    return settings.BOOKING_CANCEL_HOURS


class StadiumQuerySet(models.QuerySet):
    def public(self):
        """Stadiums anyone can see and book: approved by admin and switched on by the owner."""
        return self.filter(status=Stadium.Status.APPROVED, is_active=True)

    def visible_to(self, user):
        if user.is_authenticated and (user.is_staff or user.is_superuser):
            return self.all()
        if user.is_authenticated:
            return self.filter(Q(status=Stadium.Status.APPROVED, is_active=True) | Q(owner=user))
        return self.public()


class Stadium(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار المراجعة"
        APPROVED = "approved", "معتمد"
        REJECTED = "rejected", "مرفوض"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="stadiums", verbose_name="المالك")
    name = models.CharField("اسم الملعب", max_length=120)
    size = models.CharField("نوع الملعب", max_length=2, choices=PitchSize.choices, default=PitchSize.FIVE)
    surface = models.CharField("نوع الأرضية", max_length=20, choices=Surface.choices, default=Surface.ARTIFICIAL)
    city = models.CharField("المدينة", max_length=60, choices=[(c, c) for c in SAUDI_CITIES])
    district = models.CharField("الحي", max_length=80)
    address = models.CharField("العنوان", max_length=200, blank=True)
    map_url = models.URLField("رابط الموقع على الخريطة", blank=True)
    description = models.TextField("وصف الملعب", max_length=1500, blank=True)
    price_per_hour = models.DecimalField(
        "السعر للساعة (ر.س)", max_digits=7, decimal_places=2,
        validators=[MinValueValidator(Decimal("10")), MaxValueValidator(Decimal("5000"))],
    )
    slot_minutes = models.PositiveSmallIntegerField(
        "مدة الحجز الواحد", choices=[(60, "ساعة"), (90, "ساعة ونص"), (120, "ساعتين")], default=60,
    )
    cover = models.ImageField("صورة الغلاف", upload_to="stadiums/covers/", blank=True)

    # Pricing & booking rules (owner's "الأسعار وأوقات العمل" page).
    peak_price_per_hour = models.DecimalField(
        "سعر الساعة وقت الذروة", max_digits=7, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("10")), MaxValueValidator(Decimal("5000"))],
    )
    peak_starts_at = models.TimeField("الذروة تبدأ من", null=True, blank=True, help_text="كل حجز يبدأ من هالوقت لين القفل.")
    weekend_price_per_hour = models.DecimalField(
        "سعر الساعة الجمعة والسبت", max_digits=7, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("10")), MaxValueValidator(Decimal("5000"))],
    )
    min_slots = models.PositiveSmallIntegerField(
        "أقل مدة للحجز", default=1, choices=[(1, "فترة وحدة"), (2, "فترتين"), (3, "٣ فترات")],
    )
    cancel_hours = models.PositiveSmallIntegerField(
        "الإلغاء مسموح قبل الموعد بـ (ساعات)", default=default_cancel_hours, validators=[MaxValueValidator(72)],
    )
    requires_approval = models.BooleanField(
        "الحجز يحتاج موافقتي", default=False, help_text="لو شغلته، كل حجز جديد ينتظر قبولك قبل ما يتأكد.",
    )

    has_lighting = models.BooleanField("إضاءة ليلية", default=True)
    has_parking = models.BooleanField("مواقف", default=False)
    has_changing_rooms = models.BooleanField("غرف تبديل", default=False)
    has_showers = models.BooleanField("دشّات", default=False)
    has_water = models.BooleanField("مياه شرب", default=False)
    has_cafe = models.BooleanField("كافيه", default=False)

    status = models.CharField("حالة الاعتماد", max_length=10, choices=Status.choices, default=Status.PENDING)
    review_note = models.CharField("ملاحظة المراجعة", max_length=250, blank=True)
    is_active = models.BooleanField("يستقبل حجوزات", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = StadiumQuerySet.as_manager()

    AMENITIES = ("has_lighting", "has_parking", "has_changing_rooms", "has_showers", "has_water", "has_cafe")

    class Meta:
        verbose_name = "ملعب"
        verbose_name_plural = "الملاعب"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "is_active", "city", "size"])]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("stadiums:detail", args=[self.pk])

    @property
    def players(self):
        """Players on the pitch for both teams, e.g. 10 for خماسي."""
        return int(self.size) * 2

    @property
    def is_public(self):
        return self.status == self.Status.APPROVED and self.is_active

    @property
    def amenities(self):
        return [self._meta.get_field(name).verbose_name for name in self.AMENITIES if getattr(self, name)]

    def price_for(self, minutes, rate=None):
        rate = self.price_per_hour if rate is None else rate
        return (rate * Decimal(minutes) / Decimal(60)).quantize(Decimal("0.01"))

    @property
    def slot_price(self):
        return self.price_for(self.slot_minutes)

    @property
    def has_flexible_pricing(self):
        return bool(self.weekend_price_per_hour or (self.peak_price_per_hour and self.peak_starts_at))

    def is_peak(self, start, day):
        """A slot is peak from peak_starts_at until closing, including the after-midnight part."""
        if not (self.peak_price_per_hour and self.peak_starts_at):
            return False
        local = timezone.localtime(start)
        return local.date() > day or local.time() >= self.peak_starts_at

    def hourly_rate(self, start, day):
        """Price per hour for a slot of the opening day `day`: peak beats weekend, weekend beats the base price."""
        if self.is_peak(start, day):
            return self.peak_price_per_hour
        if self.weekend_price_per_hour and day.weekday() in WEEKEND:
            return self.weekend_price_per_hour
        return self.price_per_hour

    @property
    def lowest_slot_price(self):
        rates = [r for r in (self.price_per_hour, self.peak_price_per_hour, self.weekend_price_per_hour) if r]
        return self.price_for(self.slot_minutes, min(rates))

    # ---- Availability -------------------------------------------------

    def hours_for(self, day):
        """WorkingHours for a calendar date, or None when closed."""
        hours = next((h for h in self.working_hours.all() if h.weekday == day.weekday()), None)
        return None if hours is None or hours.is_closed else hours

    def opening_window(self, day):
        """(open, close) aware datetimes for a date. Closing at or before opening means after midnight."""
        hours = self.hours_for(day)
        if hours is None:
            return None
        tz = timezone.get_current_timezone()
        start = timezone.make_aware(datetime.combine(day, hours.opens_at), tz)
        end = timezone.make_aware(datetime.combine(day, hours.closes_at), tz)
        if end <= start:
            end += timedelta(days=1)
        return start, end

    def slots_for(self, day, now=None):
        """Every slot of a date's opening window: dicts with start, end, price, what holds it and whether it's bookable.

        `booking` is the pending/confirmed booking holding the slot, `closure` a holiday or maintenance block.
        """
        window = self.opening_window(day)
        if window is None:
            return []
        start, end = window
        step = timedelta(minutes=self.slot_minutes)
        now = now or timezone.now()
        bookings = list(self.bookings.active().filter(start__lt=end, end__gt=start).select_related("player"))
        closures = list(self.closures.filter(start__lt=end, end__gt=start))
        slots = []
        cursor = start
        while cursor + step <= end:
            slot_end = cursor + step
            booking = next((b for b in bookings if b.start < slot_end and b.end > cursor), None)
            closure = next((c for c in closures if c.start < slot_end and c.end > cursor), None)
            rate = self.hourly_rate(cursor, day)
            slots.append({
                "start": cursor,
                "end": slot_end,
                "price": self.price_for(self.slot_minutes, rate),
                "peak": rate != self.price_per_hour,
                "booking": booking,
                "closure": closure,
                "taken": booking is not None,
                "closed": closure is not None,
                "past": cursor <= now,
                "available": booking is None and closure is None and cursor > now,
            })
            cursor = slot_end
        return slots

    def open_minutes(self, day):
        """Minutes the stadium is open on a date, before closures."""
        window = self.opening_window(day)
        return int((window[1] - window[0]).total_seconds() // 60) if window else 0

    def has_free_slot(self, day, now=None):
        return any(s["available"] for s in self.slots_for(day, now))


class WorkingHours(models.Model):
    stadium = models.ForeignKey(Stadium, on_delete=models.CASCADE, related_name="working_hours")
    weekday = models.PositiveSmallIntegerField("اليوم", choices=WEEKDAYS)
    opens_at = models.TimeField("يفتح", default=time(16, 0))
    closes_at = models.TimeField("يقفل", default=time(0, 0), help_text="لو وقت القفل قبل وقت الفتح، يعني بعد نص الليل.")
    is_closed = models.BooleanField("مقفل هاليوم", default=False)

    class Meta:
        verbose_name = "وقت عمل"
        verbose_name_plural = "أوقات العمل"
        constraints = [models.UniqueConstraint(fields=["stadium", "weekday"], name="unique_hours_per_day")]
        ordering = ["stadium", "weekday"]

    def __str__(self):
        return f"{self.stadium} · {self.get_weekday_display()}"

    def clean(self):
        if not self.is_closed and self.opens_at == self.closes_at:
            raise ValidationError("وقت الفتح ووقت القفل نفس الشي. لو الملعب مقفل اختر «مقفل هاليوم».")

    @property
    def overnight(self):
        return not self.is_closed and self.closes_at <= self.opens_at


class Closure(models.Model):
    """A time the stadium can't be booked: a holiday, maintenance or a private event."""

    class Kind(models.TextChoices):
        HOLIDAY = "holiday", "إجازة"
        MAINTENANCE = "maintenance", "صيانة"
        PRIVATE = "private", "مناسبة خاصة"

    stadium = models.ForeignKey(Stadium, on_delete=models.CASCADE, related_name="closures")
    kind = models.CharField("السبب", max_length=12, choices=Kind.choices, default=Kind.MAINTENANCE)
    start = models.DateTimeField("من")
    end = models.DateTimeField("إلى")
    note = models.CharField("ملاحظة", max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "إغلاق"
        verbose_name_plural = "الإغلاقات"
        ordering = ["start"]
        constraints = [models.CheckConstraint(condition=Q(end__gt=F("start")), name="closure_end_after_start")]

    def __str__(self):
        return f"{self.stadium} · {self.get_kind_display()}"


class StadiumPhoto(models.Model):
    stadium = models.ForeignKey(Stadium, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField("الصورة", upload_to="stadiums/photos/")
    caption = models.CharField("وصف الصورة", max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "صورة ملعب"
        verbose_name_plural = "صور الملاعب"
        ordering = ["created_at"]

    def __str__(self):
        return self.caption or f"صورة {self.stadium}"


DEFAULT_HOURS = {weekday: (time(16, 0), time(0, 0)) for weekday, _ in WEEKDAYS}


def create_default_hours(stadium):
    WorkingHours.objects.bulk_create(
        [WorkingHours(stadium=stadium, weekday=d, opens_at=o, closes_at=c) for d, (o, c) in DEFAULT_HOURS.items()],
        ignore_conflicts=True,
    )
