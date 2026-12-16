import math

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from accounts.models import SAUDI_CITIES
from stadiums.models import PitchSize


class Tournament(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "مسودة"
        OPEN = "open", "التسجيل مفتوح"
        ONGOING = "ongoing", "جارية"
        FINISHED = "finished", "انتهت"

    name = models.CharField("اسم البطولة", max_length=100)
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tournaments", verbose_name="المنظم")
    city = models.CharField("المدينة", max_length=60, choices=[(c, c) for c in SAUDI_CITIES])
    stadium = models.ForeignKey("stadiums.Stadium", on_delete=models.SET_NULL, null=True, blank=True, related_name="tournaments", verbose_name="الملعب")
    size = models.CharField("نوع الملعب", max_length=2, choices=PitchSize.choices, default=PitchSize.FIVE)
    description = models.TextField("عن البطولة", max_length=1500, blank=True)
    rules = models.TextField("الشروط والقوانين", max_length=3000, blank=True)
    starts_on = models.DateField("تاريخ البداية")
    registration_closes = models.DateField("آخر يوم للتسجيل")
    max_teams = models.PositiveSmallIntegerField("عدد الفرق", choices=[(4, "٤ فرق"), (8, "٨ فرق"), (16, "١٦ فريق")], default=8)
    min_players = models.PositiveSmallIntegerField("أقل عدد لاعبين في الفريق", default=5, validators=[MinValueValidator(3), MaxValueValidator(25)])
    entry_fee = models.DecimalField("رسوم التسجيل للفريق (ر.س)", max_digits=7, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    prize = models.CharField("الجائزة", max_length=150, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.DRAFT)
    bracket_size = models.PositiveSmallIntegerField("حجم الجدول", null=True, blank=True, editable=False)
    champion = models.ForeignKey("Entry", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="البطل")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "بطولة"
        verbose_name_plural = "البطولات"
        ordering = ["starts_on", "pk"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("tournaments:detail", args=[self.pk])

    @property
    def is_public(self):
        return self.status != self.Status.DRAFT

    def registration_open(self, today=None):
        today = today or timezone.localdate()
        return self.status == self.Status.OPEN and today <= self.registration_closes

    @property
    def spots_left(self):
        return max(self.max_teams - self.entries.count(), 0)

    @property
    def rounds(self):
        return int(math.log2(self.bracket_size or self.max_teams))

    def round_name(self, number):
        left = self.rounds - number
        return {0: "النهائي", 1: "نصف النهائي", 2: "ربع النهائي", 3: "دور الـ16"}.get(left, f"الدور {number}")


class Entry(models.Model):
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="entries")
    team = models.ForeignKey("teams.Team", on_delete=models.CASCADE, related_name="tournament_entries")
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "فريق مسجّل"
        verbose_name_plural = "الفرق المسجّلة"
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["tournament", "team"], name="one_entry_per_tournament")]

    def __str__(self):
        return str(self.team)


class Fixture(models.Model):
    """One knockout game. Round 1 is the first round; the winner moves to (round + 1, slot // 2)."""

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="fixtures")
    round = models.PositiveSmallIntegerField("الدور")
    slot = models.PositiveSmallIntegerField("الترتيب")
    home = models.ForeignKey(Entry, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    away = models.ForeignKey(Entry, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    scheduled_at = models.DateTimeField("الموعد", null=True, blank=True)
    home_score = models.PositiveSmallIntegerField(null=True, blank=True)
    away_score = models.PositiveSmallIntegerField(null=True, blank=True)
    winner = models.ForeignKey(Entry, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    is_bye = models.BooleanField(default=False)

    class Meta:
        verbose_name = "مباراة بطولة"
        verbose_name_plural = "مباريات البطولات"
        ordering = ["round", "slot"]
        constraints = [models.UniqueConstraint(fields=["tournament", "round", "slot"], name="one_fixture_per_slot")]

    def __str__(self):
        return f"{self.home or '؟'} × {self.away or '؟'}"

    @property
    def is_played(self):
        return self.winner_id is not None and not self.is_bye

    @property
    def ready(self):
        return self.home_id is not None and self.away_id is not None and self.winner_id is None

    @property
    def round_label(self):
        return self.tournament.round_name(self.round)

    @property
    def went_to_penalties(self):
        return self.is_played and self.home_score == self.away_score


class FixtureEvent(models.Model):
    class Kind(models.TextChoices):
        GOAL = "goal", "هدف"
        OWN_GOAL = "own_goal", "هدف عكسي"
        YELLOW = "yellow", "بطاقة صفراء"
        RED = "red", "بطاقة حمراء"

    fixture = models.ForeignKey(Fixture, on_delete=models.CASCADE, related_name="events")
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="events", verbose_name="الفريق")
    kind = models.CharField("النوع", max_length=8, choices=Kind.choices)
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tournament_events", verbose_name="اللاعب")
    assist = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="tournament_assists", verbose_name="صانع الهدف",
    )
    minute = models.PositiveSmallIntegerField("الدقيقة", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(130)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "حدث مباراة"
        verbose_name_plural = "أحداث المباريات"
        ordering = ["minute", "created_at", "pk"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.player}"

    @property
    def is_goal(self):
        return self.kind in (self.Kind.GOAL, self.Kind.OWN_GOAL)
