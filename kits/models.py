"""Saved jersey designs. The editable design lives in ``config`` (validated by schema.clean); the preview images are
only pictures of it. Logos and previews are private files served through views that check permission."""
import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse

from professionals.storage import private_storage

from . import catalog


def team_logo_path(instance, filename):
    return f"kits/logos/{uuid.uuid4().hex}.png"


def sponsor_logo_path(instance, filename):
    return f"kits/sponsors/{uuid.uuid4().hex}.png"


def preview_path(instance, filename):
    return f"kits/previews/{uuid.uuid4().hex}.png"


class JerseyDesign(models.Model):
    class Visibility(models.TextChoices):
        PRIVATE = "private", "لي بس"
        TEAM = "team", "لفريقي"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="jersey_designs")
    team = models.ForeignKey("teams.Team", on_delete=models.SET_NULL, null=True, blank=True, related_name="jersey_designs",
                             verbose_name="الفريق")
    name = models.CharField("اسم التصميم", max_length=60)
    sport = models.CharField("الرياضة", max_length=10, choices=catalog.SPORTS, default="football")
    kit_type = models.CharField("نوع الطقم", max_length=10, choices=catalog.KIT_TYPES, default="home")
    template = models.CharField("التصميم", max_length=12, default="plain")
    config = models.JSONField("إعدادات التصميم", default=dict)
    team_logo = models.ImageField(upload_to=team_logo_path, storage=private_storage, blank=True)
    sponsor_logo = models.ImageField(upload_to=sponsor_logo_path, storage=private_storage, blank=True)
    preview = models.ImageField(upload_to=preview_path, storage=private_storage, blank=True)
    preview_back = models.ImageField(upload_to=preview_path, storage=private_storage, blank=True)
    visibility = models.CharField("مين يشوفه", max_length=8, choices=Visibility.choices, default=Visibility.PRIVATE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تصميم طقم"
        verbose_name_plural = "تصاميم الأطقم"
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["owner", "-updated_at"])]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("kits:detail", args=[self.pk])

    @property
    def colors(self):
        return (self.config or {}).get("colors", {})
