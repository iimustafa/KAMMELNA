import secrets
from datetime import timedelta

from django.conf import settings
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
        return self.filter(status=Booking.Status.CONFIRMED)

    def upcoming(self):
        return self.active().filter(end__gt=timezone.now())

    def past(self):
        return self.active().filter(end__lte=timezone.now())

    def overlapping(self, start, end):
        return self.filter(start__lt=end, end__gt=start)


class Booking(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "confirmed", "مؤكد"
        CANCELLED = "cancelled", "ملغي"

    reference = models.CharField("رقم الحجز", max_length=12, unique=True, editable=False)
    stadium = models.ForeignKey(Stadium, on_delete=models.PROTECT, related_name="bookings", verbose_name="الملعب")
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bookings", verbose_name="صاحب الحجز")
    start = models.DateTimeField("البداية")
    end = models.DateTimeField("النهاية")
    total_price = models.DecimalField("المبلغ (ر.س)", max_digits=8, decimal_places=2)
    note = models.CharField("ملاحظة للملعب", max_length=250, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.CONFIRMED)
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
            # Last line of defence against double booking: two confirmed bookings can't start at the same slot.
            models.UniqueConstraint(
                fields=["stadium", "start"], condition=Q(status="confirmed"), name="unique_confirmed_slot",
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
        return self.status == self.Status.CANCELLED

    @property
    def is_past(self):
        return self.end <= timezone.now()

    @property
    def is_upcoming(self):
        return not self.is_cancelled and not self.is_past

    @property
    def state(self):
        """Display state: upcoming, played or cancelled."""
        if self.is_cancelled:
            return "cancelled"
        return "played" if self.is_past else "upcoming"

    @property
    def cancel_deadline(self):
        return self.start - timedelta(hours=settings.BOOKING_CANCEL_HOURS)

    def can_cancel(self, user, now=None):
        if not user.is_authenticated or self.is_cancelled:
            return False
        now = now or timezone.now()
        if self.start <= now:
            return False
        if user.is_staff or user.is_superuser or user == self.stadium.owner:
            return True
        return user == self.player and now <= self.cancel_deadline

    def can_view(self, user):
        return user.is_authenticated and (
            user == self.player or user == self.stadium.owner or user.is_staff or user.is_superuser
        )
