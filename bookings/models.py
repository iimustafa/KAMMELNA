import secrets
from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from stadiums.models import Stadium

REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_reference():
    while True:
        ref = "KM-" + "".join(secrets.choice(REF_ALPHABET) for _ in range(6))
        if not Booking.objects.filter(reference=ref).exists():
            return ref


class BookingQuerySet(models.QuerySet):
    def active(self):
        """Bookings that hold their slot: confirmed, or pending the owner's answer."""
        return self.filter(status__in=Booking.HOLDING)

    def confirmed(self):
        return self.filter(status=Booking.Status.CONFIRMED)

    def upcoming(self):
        return self.active().filter(end__gt=timezone.now())

    def past(self):
        return self.confirmed().filter(end__lte=timezone.now())

    def overlapping(self, start, end):
        return self.filter(start__lt=end, end__gt=start)

    def paid(self):
        """Money actually collected: the owner recorded the payment."""
        return self.confirmed().filter(attendance=Booking.Attendance.PAID)

    def due(self, now=None):
        """Played confirmed bookings the owner hasn't recorded as paid or no-show yet."""
        return self.confirmed().filter(end__lte=now or timezone.now(), attendance="")


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار الموافقة"
        CONFIRMED = "confirmed", "مؤكد"
        CANCELLED = "cancelled", "ملغي"
        REJECTED = "rejected", "مرفوض"

    class Attendance(models.TextChoices):
        PAID = "paid", "حضر ودفع"
        NO_SHOW = "no_show", "ما حضر"

    HOLDING = (Status.PENDING, Status.CONFIRMED)

    reference = models.CharField("رقم الحجز", max_length=12, unique=True, editable=False)
    stadium = models.ForeignKey(Stadium, on_delete=models.PROTECT, related_name="bookings", verbose_name="الملعب")
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bookings", verbose_name="صاحب الحجز")
    start = models.DateTimeField("البداية")
    end = models.DateTimeField("النهاية")
    total_price = models.DecimalField("المبلغ (ر.س)", max_digits=8, decimal_places=2)
    note = models.CharField("ملاحظة للملعب", max_length=250, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.CONFIRMED)
    confirmed_at = models.DateTimeField("وقت التأكيد", null=True, blank=True)
    attendance = models.CharField("الحضور والدفع", max_length=8, choices=Attendance.choices, blank=True)
    recorded_at = models.DateTimeField("وقت تسجيل الدفع", null=True, blank=True)
    cancelled_at = models.DateTimeField("وقت الإلغاء", null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="ألغاه",
    )
    cancel_reason = models.CharField("سبب الإلغاء", max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = BookingQuerySet.as_manager()

    class Meta:
        verbose_name = "حجز"
        verbose_name_plural = "الحجوزات"
        ordering = ["-start"]
        indexes = [models.Index(fields=["stadium", "status", "start"]), models.Index(fields=["player", "status", "start"])]
        constraints = [
            models.CheckConstraint(condition=Q(end__gt=F("start")), name="booking_end_after_start"),
            # Last line of defence against double booking: two slot-holding bookings can't start at the same time.
            models.UniqueConstraint(
                fields=["stadium", "start"], condition=Q(status__in=["pending", "confirmed"]), name="unique_active_slot",
            ),
        ]

    def __str__(self):
        return f"{self.reference} · {self.stadium}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = generate_reference()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("bookings:detail", args=[self.reference])

    @property
    def minutes(self):
        return int((self.end - self.start).total_seconds() // 60)

    @property
    def is_cancelled(self):
        return self.status in (self.Status.CANCELLED, self.Status.REJECTED)

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING

    @property
    def is_confirmed(self):
        return self.status == self.Status.CONFIRMED

    @property
    def is_past(self):
        return self.end <= timezone.now()

    @property
    def has_started(self):
        return self.start <= timezone.now()

    @property
    def is_upcoming(self):
        return self.status in self.HOLDING and not self.is_past

    @property
    def is_paid(self):
        return self.attendance == self.Attendance.PAID

    @property
    def state(self):
        """What to show: pending, expired, upcoming, awaiting (played, payment not recorded), completed,
        no_show, cancelled or rejected."""
        if self.status == self.Status.CANCELLED:
            return "cancelled"
        if self.status == self.Status.REJECTED:
            return "rejected"
        if self.is_pending:
            return "expired" if self.has_started else "pending"
        if not self.is_past:
            return "upcoming"
        if self.attendance == self.Attendance.PAID:
            return "completed"
        if self.attendance == self.Attendance.NO_SHOW:
            return "no_show"
        return "awaiting"

    STATE_LABELS = {
        "pending": "بانتظار الموافقة",
        "expired": "انتهى بدون رد",
        "upcoming": "مؤكد",
        "awaiting": "بانتظار الدفع",
        "completed": "مكتمل",
        "no_show": "ما حضر",
        "cancelled": "ملغي",
        "rejected": "مرفوض",
    }

    @property
    def state_label(self):
        return self.STATE_LABELS[self.state]

    PAYMENT_LABELS = {
        "pending": "الدفع في الملعب", "upcoming": "الدفع في الملعب", "awaiting": "بانتظار تسجيل الدفع",
        "completed": "مدفوع", "no_show": "ما انحسب حضور", "expired": "—", "cancelled": "—", "rejected": "—",
    }

    @property
    def payment_label(self):
        """For the player: has this booking been paid? Players pay at the stadium; the owner records it."""
        return self.PAYMENT_LABELS[self.state]

    @property
    def cancel_deadline(self):
        return self.start - timedelta(hours=self.stadium.cancel_hours)

    def is_manager(self, user):
        return user.is_authenticated and (user.is_staff or user.is_superuser or user == self.stadium.owner)

    def can_cancel(self, user, now=None):
        if not user.is_authenticated or self.status not in self.HOLDING:
            return False
        now = now or timezone.now()
        if self.start <= now:
            return False
        if self.is_manager(user):
            return True
        # A request the owner hasn't answered yet can be withdrawn any time before the game.
        return user == self.player and (self.is_pending or now <= self.cancel_deadline)

    def can_answer(self, user, now=None):
        """Accept or reject a pending request: the stadium side, before the game starts."""
        return self.is_pending and self.is_manager(user) and self.start > (now or timezone.now())

    def can_record(self, user, now=None):
        """Mark paid or no-show: the stadium side, once the game has started."""
        return self.is_confirmed and self.is_manager(user) and self.start <= (now or timezone.now())

    def can_review(self, user):
        return (
            user == self.player and self.is_confirmed and self.is_past
            and self.attendance != self.Attendance.NO_SHOW and not hasattr(self, "review")
        )

    def can_view(self, user):
        return user.is_authenticated and (user == self.player or self.is_manager(user))


class Review(models.Model):
    """A player's rating of a stadium after a game they played there; one per booking."""

    RATING = [MinValueValidator(1), MaxValueValidator(5)]

    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name="review", verbose_name="الحجز")
    stadium = models.ForeignKey(Stadium, on_delete=models.CASCADE, related_name="reviews", verbose_name="الملعب")
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews", verbose_name="اللاعب")
    overall = models.PositiveSmallIntegerField("التقييم العام", validators=RATING)
    cleanliness = models.PositiveSmallIntegerField("النظافة", validators=RATING)
    pitch = models.PositiveSmallIntegerField("جودة الأرضية", validators=RATING)
    facilities = models.PositiveSmallIntegerField("الإضاءة والمرافق", validators=RATING)
    comment = models.TextField("تعليقك", max_length=800, blank=True)
    reply = models.TextField("رد الملعب", max_length=800, blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    ASPECTS = ("overall", "cleanliness", "pitch", "facilities")

    class Meta:
        verbose_name = "تقييم"
        verbose_name_plural = "التقييمات"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.stadium} · {self.overall}/5"
