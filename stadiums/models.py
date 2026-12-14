from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import SAUDI_CITIES


class Sport(models.TextChoices):
    FOOTBALL = "football", "كرة قدم"
    PADEL = "padel", "بادل"
    BASKETBALL = "basketball", "كرة سلة"
    VOLLEYBALL = "volleyball", "كرة طائرة"
    TENNIS = "tennis", "تنس"


class Surface(models.TextChoices):
    ARTIFICIAL = "artificial", "عشب صناعي"
    NATURAL = "natural", "عشب طبيعي"
    HARD = "hard", "أرضية صلبة"
    INDOOR = "indoor", "صالة مغلقة"


# Saudi week: Sunday first. Python weekday(): Monday=0 … Sunday=6.
WEEKDAYS = [
    (6, "الأحد"), (0, "الاثنين"), (1, "الثلاثاء"), (2, "الأربعاء"),
    (3, "الخميس"), (4, "الجمعة"), (5, "السبت"),
]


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
    sport = models.CharField("الرياضة", max_length=20, choices=Sport.choices, default=Sport.FOOTBALL)
    surface = models.CharField("نوع الأرضية", max_length=20, choices=Surface.choices, default=Surface.ARTIFICIAL)
    capacity = models.PositiveSmallIntegerField(
        "عدد اللاعبين", default=10, validators=[MinValueValidator(2), MaxValueValidator(30)],
        help_text="مجموع اللاعبين في الفريقين، مثل ١٠ للخماسي.",
    )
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
        indexes = [models.Index(fields=["status", "is_active", "city", "sport"])]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("stadiums:detail", args=[self.pk])

    @property
    def is_public(self):
        return self.status == self.Status.APPROVED and self.is_active

    @property
    def amenities(self):
        return [self._meta.get_field(name).verbose_name for name in self.AMENITIES if getattr(self, name)]

    def price_for(self, minutes):
        return (self.price_per_hour * Decimal(minutes) / Decimal(60)).quantize(Decimal("0.01"))

    @property
    def slot_price(self):
        return self.price_for(self.slot_minutes)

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
        """Every bookable slot for a date: dicts with start, end and whether it can be booked."""
        window = self.opening_window(day)
        if window is None:
            return []
        start, end = window
        step = timedelta(minutes=self.slot_minutes)
        now = now or timezone.now()
        taken = list(self.bookings.active().filter(start__lt=end, end__gt=start).values_list("start", "end"))
        slots = []
        cursor = start
        while cursor + step <= end:
            slot_end = cursor + step
            is_taken = any(s < slot_end and e > cursor for s, e in taken)
            slots.append({
                "start": cursor,
                "end": slot_end,
                "taken": is_taken,
                "past": cursor <= now,
                "available": not is_taken and cursor > now,
            })
            cursor = slot_end
        return slots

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
