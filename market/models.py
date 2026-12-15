from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse

from accounts.models import SAUDI_CITIES


class Category(models.TextChoices):
    PHOTOGRAPHER = "photographer", "مصور رياضي"
    REFEREE = "referee", "حكم"
    COMMENTATOR = "commentator", "معلّق"
    KIT_DESIGNER = "kit_designer", "مصمم أطقم"
    OTHER = "other", "خدمات ثانية"


CATEGORY_ICONS = {"photographer": "◎", "referee": "⚑", "commentator": "🎙", "kit_designer": "✂", "other": "✦"}


class ServiceQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)


class Service(models.Model):
    class Unit(models.TextChoices):
        MATCH = "match", "للمباراة"
        HOUR = "hour", "للساعة"
        DAY = "day", "لليوم"
        PROJECT = "project", "للطلب"

    provider = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="services", verbose_name="مقدم الخدمة")
    category = models.CharField("نوع الخدمة", max_length=14, choices=Category.choices)
    title = models.CharField("اسم الخدمة", max_length=90)
    description = models.TextField("وصف الخدمة", max_length=1200)
    city = models.CharField("المدينة", max_length=60, choices=[(c, c) for c in SAUDI_CITIES])
    price = models.DecimalField("السعر (ر.س)", max_digits=8, decimal_places=2, validators=[MinValueValidator(0)])
    unit = models.CharField("السعر", max_length=8, choices=Unit.choices, default=Unit.MATCH)
    image = models.ImageField("صورة", upload_to="services/", blank=True)
    is_active = models.BooleanField("الخدمة معروضة", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ServiceQuerySet.as_manager()

    class Meta:
        verbose_name = "خدمة"
        verbose_name_plural = "الخدمات"
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("market:detail", args=[self.pk])

    @property
    def icon(self):
        return CATEGORY_ICONS.get(self.category, "✦")


class ServiceRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار الرد"
        ACCEPTED = "accepted", "مقبول"
        DECLINED = "declined", "مرفوض"
        COMPLETED = "completed", "مكتمل"
        CANCELLED = "cancelled", "ملغي"

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="requests")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="service_requests")
    needed_on = models.DateField("متى تحتاجها؟")
    details = models.TextField("وش تحتاج بالضبط؟", max_length=800)
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.PENDING)
    provider_note = models.CharField("رد مقدم الخدمة", max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "طلب خدمة"
        verbose_name_plural = "طلبات الخدمات"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.requester} — {self.service}"

    def get_absolute_url(self):
        return reverse("market:request", args=[self.pk])

    @property
    def is_open(self):
        return self.status in (self.Status.PENDING, self.Status.ACCEPTED)

    def can_view(self, user):
        return user.is_authenticated and (user.pk in (self.requester_id, self.service.provider_id) or user.is_staff)
