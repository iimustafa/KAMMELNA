import math

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import SAUDI_CITIES
from stadiums.models import PitchSize
from teams.models import Sport

from .bracket import bracket_size_for

MAX_BRACKET = 32


class Tournament(models.Model):
    """A single-elimination tournament.

    Lifecycle: draft → open (registration) → closed (registration over) → upcoming (bracket published, before
    the first result) → ongoing (first result confirmed) → finished (champion crowned). Any state before finished
    can become cancelled. The stored values of the original four states are kept so existing rows stay valid.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "مسودة"
        OPEN = "open", "التسجيل مفتوح"
        CLOSED = "closed", "التسجيل مقفل"
        UPCOMING = "upcoming", "قادمة"
        ONGOING = "ongoing", "جارية"
        FINISHED = "finished", "انتهت"
        CANCELLED = "cancelled", "ملغية"

    class Format(models.TextChoices):
        KNOCKOUT = "knockout", "خروج المغلوب"

    class Seeding(models.TextChoices):
        RANDOM = "random", "قرعة عشوائية"
        MANUAL = "manual", "ترتيب يدوي (تصنيف)"

    name = models.CharField("اسم البطولة", max_length=100)
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tournaments", verbose_name="المنظم")
    sport = models.CharField("الرياضة", max_length=10, choices=Sport.choices, default=Sport.FOOTBALL)
    format = models.CharField("نظام البطولة", max_length=10, choices=Format.choices, default=Format.KNOCKOUT)
    logo = models.ImageField("شعار أو غلاف البطولة", upload_to="tournaments/", blank=True)
    city = models.CharField("المدينة", max_length=60, choices=[(c, c) for c in SAUDI_CITIES])
    stadium = models.ForeignKey("stadiums.Stadium", on_delete=models.SET_NULL, null=True, blank=True, related_name="tournaments", verbose_name="الملعب")
    size = models.CharField("نوع الملعب", max_length=2, choices=PitchSize.choices, default=PitchSize.FIVE)
    description = models.TextField("عن البطولة", max_length=1500, blank=True)
    rules = models.TextField("الشروط والقوانين", max_length=3000, blank=True)
    requirements = models.TextField("متطلبات التسجيل", max_length=1000, blank=True,
                                    help_text="مثلاً: هوية لكل لاعب، زي موحد، حضور القائد للاجتماع الفني.")
    registration_opens = models.DateField("بداية التسجيل", null=True, blank=True, help_text="اتركه فاضي لو التسجيل يبدأ أول ما تفتحه.")
    registration_closes = models.DateField("آخر يوم للتسجيل")
    starts_on = models.DateField("تاريخ البداية")
    ends_on = models.DateField("تاريخ النهاية", null=True, blank=True)
    min_teams = models.PositiveSmallIntegerField("أقل عدد فرق", default=2, validators=[MinValueValidator(2), MaxValueValidator(MAX_BRACKET)])
    max_teams = models.PositiveSmallIntegerField("أقصى عدد فرق", default=8, validators=[MinValueValidator(2), MaxValueValidator(MAX_BRACKET)])
    min_players = models.PositiveSmallIntegerField("أقل عدد لاعبين في الفريق", default=5, validators=[MinValueValidator(3), MaxValueValidator(25)])
    max_players = models.PositiveSmallIntegerField("أقصى عدد لاعبين في الفريق", null=True, blank=True,
                                                   validators=[MinValueValidator(3), MaxValueValidator(30)])
    requires_approval = models.BooleanField("التسجيل يحتاج موافقتي", default=False)
    seeding = models.CharField("طريقة القرعة", max_length=8, choices=Seeding.choices, default=Seeding.RANDOM)
    entry_fee = models.DecimalField("رسوم التسجيل للفريق (ر.س)", max_digits=7, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    prize = models.CharField("الجائزة", max_length=150, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.DRAFT)
    cancel_reason = models.CharField("سبب الإلغاء", max_length=250, blank=True)
    bracket_size = models.PositiveSmallIntegerField("حجم الجدول", null=True, blank=True, editable=False)
    bracket_published_at = models.DateTimeField(null=True, blank=True, editable=False)
    champion = models.ForeignKey("Entry", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="البطل")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "بطولة"
        verbose_name_plural = "البطولات"
        ordering = ["starts_on", "pk"]
        indexes = [models.Index(fields=["status", "starts_on"])]
        constraints = [
            models.CheckConstraint(condition=Q(min_teams__lte=F("max_teams")), name="tournament_min_teams_le_max"),
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("tournaments:detail", args=[self.pk])

    @property
    def is_public(self):
        return self.status != self.Status.DRAFT

    @property
    def is_live(self):
        """Bracket published and not over."""
        return self.status in (self.Status.UPCOMING, self.Status.ONGOING)

    @property
    def is_over(self):
        return self.status in (self.Status.FINISHED, self.Status.CANCELLED)

    def is_managed_by(self, user):
        return user.is_authenticated and (user.pk == self.organizer_id or user.is_staff)

    def registration_open(self, today=None):
        today = today or timezone.localdate()
        if self.status != self.Status.OPEN or today > self.registration_closes:
            return False
        return self.registration_opens is None or today >= self.registration_opens

    def active_entries(self):
        return self.entries.filter(status__in=Entry.ACTIVE)

    def approved_entries(self):
        return self.entries.filter(status=Entry.Status.APPROVED)

    @property
    def spots_left(self):
        return max(self.max_teams - self.active_entries().count(), 0)

    @property
    def rounds(self):
        return int(math.log2(self.bracket_size or bracket_size_for(self.max_teams)))

    def round_name(self, number):
        left = self.rounds - number
        return {0: "النهائي", 1: "نصف النهائي", 2: "ربع النهائي", 3: "دور الـ16", 4: "دور الـ32"}.get(left, f"الدور {number}")

    @property
    def current_round(self):
        """The earliest round that still has a game to play, or None."""
        return (self.fixtures.exclude(status=Fixture.Status.COMPLETED).order_by("round")
                .values_list("round", flat=True).first())


class Entry(models.Model):
    """A team's registration in a tournament. Withdrawn and rejected entries stay as history."""

    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار موافقة المنظم"
        APPROVED = "approved", "مقبول"
        REJECTED = "rejected", "مرفوض"
        WITHDRAWN = "withdrawn", "منسحب"

    ACTIVE = ("pending", "approved")

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="entries")
    team = models.ForeignKey("teams.Team", on_delete=models.CASCADE, related_name="tournament_entries")
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.APPROVED)
    seed = models.PositiveSmallIntegerField("التصنيف", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(MAX_BRACKET)])
    note = models.CharField("ملاحظة القرار", max_length=250, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "فريق مسجّل"
        verbose_name_plural = "الفرق المسجّلة"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["tournament", "team"], condition=Q(status__in=["pending", "approved"]),
                                    name="one_active_entry_per_tournament"),
        ]

    def __str__(self):
        return str(self.team)

    @property
    def is_active(self):
        return self.status in self.ACTIVE


class Fixture(models.Model):
    """One knockout game. Round 1 is the first round; the winner moves to (round + 1, slot // 2).

    The organizer saves the result first (scores, penalties if level) and it only counts once confirmed: that is
    when the winner advances. A game linked to an open match (matches.Match) brings that match's player ratings
    into the tournament statistics.
    """

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "مجدولة"
        POSTPONED = "postponed", "مؤجلة"
        ABANDONED = "abandoned", "توقفت"
        CANCELLED = "cancelled", "ملغية"
        COMPLETED = "completed", "انتهت"

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="fixtures")
    round = models.PositiveSmallIntegerField("الدور")
    slot = models.PositiveSmallIntegerField("الترتيب")
    home = models.ForeignKey(Entry, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    away = models.ForeignKey(Entry, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.SCHEDULED)
    scheduled_at = models.DateTimeField("الموعد", null=True, blank=True)
    stadium = models.ForeignKey("stadiums.Stadium", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name="الملعب")
    match = models.OneToOneField("matches.Match", on_delete=models.SET_NULL, null=True, blank=True, related_name="tournament_fixture",
                                 verbose_name="المباراة المرتبطة")
    home_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(99)])
    away_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(99)])
    home_penalties = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(99)])
    away_penalties = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(99)])
    walkover = models.BooleanField("فوز إداري", default=False)
    winner = models.ForeignKey(Entry, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    mvp = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="fixture_mvps",
                            verbose_name="أفضل لاعب في المباراة")
    note = models.CharField("ملاحظة", max_length=250, blank=True)
    is_bye = models.BooleanField(default=False)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    reminded_for = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "مباراة بطولة"
        verbose_name_plural = "مباريات البطولات"
        ordering = ["round", "slot"]
        constraints = [
            models.UniqueConstraint(fields=["tournament", "round", "slot"], name="one_fixture_per_slot"),
            models.CheckConstraint(condition=Q(home__isnull=True) | Q(away__isnull=True) | ~Q(home=F("away")),
                                   name="fixture_not_against_itself"),
            models.CheckConstraint(condition=Q(winner__isnull=True) | Q(winner=F("home")) | Q(winner=F("away")),
                                   name="fixture_winner_is_a_side"),
        ]
        indexes = [models.Index(fields=["status", "scheduled_at"])]

    def __str__(self):
        return f"{self.home or '؟'} × {self.away or '؟'}"

    def get_absolute_url(self):
        return reverse("tournaments:fixture", args=[self.tournament_id, self.pk])

    @property
    def is_confirmed(self):
        return self.status == self.Status.COMPLETED

    @property
    def is_played(self):
        """A real game with a confirmed result (not a bye)."""
        return self.is_confirmed and not self.is_bye

    @property
    def has_draft_result(self):
        return not self.is_confirmed and self.home_score is not None and self.away_score is not None

    @property
    def ready(self):
        """Both sides known and no confirmed result yet."""
        return self.home_id is not None and self.away_id is not None and not self.is_confirmed

    @property
    def round_label(self):
        return self.tournament.round_name(self.round)

    @property
    def went_to_penalties(self):
        return self.is_played and not self.walkover and self.home_score == self.away_score

    @property
    def loser(self):
        if not self.winner_id or self.is_bye:
            return None
        return self.away if self.winner_id == self.home_id else self.home

    def side_of(self, entry_id):
        if entry_id and entry_id == self.home_id:
            return "home"
        if entry_id and entry_id == self.away_id:
            return "away"
        return None


class FixtureEvent(models.Model):
    """What happened in a tournament game, entered by the organizer with the result: goals (with the assist) and cards.

    These are the only source of goals, assists and cards in the statistics, so nothing is estimated.
    """

    class Kind(models.TextChoices):
        GOAL = "goal", "هدف"
        OWN_GOAL = "own_goal", "هدف عكسي"
        YELLOW = "yellow", "بطاقة صفراء"
        RED = "red", "بطاقة حمراء"

    class Side(models.TextChoices):
        HOME = "home", "الأول"
        AWAY = "away", "الثاني"

    fixture = models.ForeignKey(Fixture, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField("النوع", max_length=8, choices=Kind.choices)
    # The side the player plays for. An own goal counts for the other side.
    side = models.CharField("الفريق", max_length=4, choices=Side.choices)
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="fixture_events", verbose_name="اللاعب")
    assist = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="fixture_assists",
                               verbose_name="صانع الهدف")
    minute = models.PositiveSmallIntegerField("الدقيقة", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(150)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "حدث مباراة بطولة"
        verbose_name_plural = "أحداث مباريات البطولات"
        ordering = ["minute", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(assist__isnull=True) | ~Q(assist=F("player")), name="fixture_event_no_self_assist"),
            models.CheckConstraint(condition=Q(assist__isnull=True) | Q(kind="goal"), name="fixture_event_assist_only_on_goal"),
        ]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.player}"

    @property
    def scoring_side(self):
        if self.kind == self.Kind.GOAL:
            return self.side
        if self.kind == self.Kind.OWN_GOAL:
            return "away" if self.side == "home" else "home"
        return None


class Appearance(models.Model):
    """A player who took part in a tournament game, for "matches played". Entered with the result."""

    fixture = models.ForeignKey(Fixture, on_delete=models.CASCADE, related_name="appearances")
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="appearances")
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tournament_appearances")

    class Meta:
        verbose_name = "مشاركة لاعب"
        verbose_name_plural = "مشاركات اللاعبين"
        constraints = [models.UniqueConstraint(fields=["fixture", "player"], name="one_appearance_per_fixture")]

    def __str__(self):
        return f"{self.player} — {self.fixture}"


class TournamentLog(models.Model):
    """What the organizer did, kept as history: registration decisions, bracket draws and resets, result changes."""

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="log")
    action = models.CharField(max_length=40)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    summary = models.CharField(max_length=250, blank=True)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "سجل بطولة"
        verbose_name_plural = "سجل البطولات"
        ordering = ["-created_at", "-pk"]

    LABELS = {
        "created": "إنشاء البطولة", "edited": "تعديل البيانات", "registration_opened": "فتح التسجيل",
        "registration_closed": "قفل التسجيل", "registered": "تسجيل فريق", "withdrawn": "انسحاب فريق", "approved": "قبول فريق",
        "rejected": "رفض فريق", "seeded": "تحديث التصنيف", "drawn": "اعتماد القرعة", "draw_reset": "إعادة القرعة",
        "scheduled": "تحديد موعد", "result_saved": "حفظ نتيجة", "result_confirmed": "اعتماد نتيجة", "result_reopened": "فتح نتيجة للتعديل",
        "walkover": "فوز إداري", "fixture_postponed": "تأجيل مباراة", "fixture_abandoned": "توقف مباراة",
        "fixture_cancelled": "إلغاء مباراة", "fixture_scheduled": "رجوع مباراة للجدول", "cancelled": "إلغاء البطولة",
    }

    def __str__(self):
        return f"{self.tournament}: {self.action}"

    @property
    def label(self):
        return self.LABELS.get(self.action, self.action)
