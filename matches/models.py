import secrets
from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Count, F, Q
from django.urls import reverse
from django.utils import timezone


class Level(models.TextChoices):
    ANY = "any", "كل المستويات"
    BEGINNER = "beginner", "مبتدئ"
    INTERMEDIATE = "intermediate", "متوسط"
    ADVANCED = "advanced", "متقدم"


# Profile.skill_level (1–5) mapped to a match level.
def level_for_skill(skill):
    if skill <= 2:
        return Level.BEGINNER
    if skill == 3:
        return Level.INTERMEDIATE
    return Level.ADVANCED


class MatchQuerySet(models.QuerySet):
    def live(self):
        return self.filter(status=Match.Status.OPEN)

    def upcoming(self, now=None):
        return self.live().filter(start__gt=now or timezone.now())

    def ended(self, now=None):
        return self.live().filter(end__lte=now or timezone.now())

    def with_counts(self):
        return self.annotate(
            joined_count=Count("participants", filter=Q(participants__status="joined"), distinct=True),
            waiting_count=Count("participants", filter=Q(participants__status="waiting"), distinct=True),
        )


class Match(models.Model):
    """An open game: a player opens their confirmed stadium booking to others, who join for a fee."""

    class Status(models.TextChoices):
        OPEN = "open", "مفتوحة"
        CANCELLED = "cancelled", "ملغية"

    booking = models.OneToOneField("bookings.Booking", on_delete=models.PROTECT, related_name="match", verbose_name="الحجز")
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="organized_matches", verbose_name="المنظم")
    team = models.ForeignKey("teams.Team", on_delete=models.SET_NULL, null=True, blank=True, related_name="matches", verbose_name="الفريق")
    # Copied from the booking (which never moves) so matches can be searched and sorted directly.
    stadium = models.ForeignKey("stadiums.Stadium", on_delete=models.PROTECT, related_name="matches", verbose_name="الملعب")
    start = models.DateTimeField("البداية")
    end = models.DateTimeField("النهاية")

    title = models.CharField("عنوان المباراة", max_length=80, blank=True, help_text="مثلاً: خماسي الخميس الودي")
    level = models.CharField("المستوى", max_length=12, choices=Level.choices, default=Level.ANY)
    capacity = models.PositiveSmallIntegerField("عدد اللاعبين", validators=[MinValueValidator(4), MaxValueValidator(30)])
    fee = models.DecimalField(
        "رسوم المشاركة للاعب (ر.س)", max_digits=6, decimal_places=2, default=0,
        validators=[MinValueValidator(0), MaxValueValidator(1000)],
    )
    description = models.TextField("تفاصيل", max_length=600, blank=True)
    status = models.CharField("الحالة", max_length=10, choices=Status.choices, default=Status.OPEN)
    cancel_reason = models.CharField("سبب الإلغاء", max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = MatchQuerySet.as_manager()

    class Meta:
        verbose_name = "مباراة"
        verbose_name_plural = "المباريات"
        ordering = ["start"]
        indexes = [models.Index(fields=["status", "start"])]
        constraints = [models.CheckConstraint(condition=Q(end__gt=F("start")), name="match_end_after_start")]

    def __str__(self):
        return self.display_title

    def get_absolute_url(self):
        return reverse("matches:detail", args=[self.pk])

    @property
    def display_title(self):
        return self.title or f"مباراة كرة قدم {self.stadium.get_size_display()}"

    @property
    def is_open(self):
        return self.status == self.Status.OPEN

    def joined(self):
        return self.participants.filter(status=Participant.Status.JOINED).select_related("player", "player__profile")

    def waiting(self):
        return self.participants.filter(status=Participant.Status.WAITING).select_related("player").order_by("queued_at", "pk")

    @property
    def joined_total(self):
        value = getattr(self, "joined_count", None)
        return value if value is not None else self.participants.filter(status=Participant.Status.JOINED).count()

    @property
    def spots_left(self):
        return max(self.capacity - self.joined_total, 0)

    @property
    def is_full(self):
        return self.spots_left == 0

    @property
    def fill_percent(self):
        return min(100, round(100 * self.joined_total / self.capacity)) if self.capacity else 0

    def has_started(self, now=None):
        return self.start <= (now or timezone.now())

    def has_ended(self, now=None):
        return self.end <= (now or timezone.now())

    @property
    def votes_close_at(self):
        return self.end + timedelta(hours=settings.MATCH_VOTE_HOURS)

    def voting_open(self, now=None):
        now = now or timezone.now()
        return self.is_open and self.end <= now < self.votes_close_at

    def voting_closed(self, now=None):
        return self.is_open and (now or timezone.now()) >= self.votes_close_at

    def checkin_open(self, now=None):
        now = now or timezone.now()
        return self.is_open and self.start - timedelta(hours=2) <= now < self.end

    def entry_for(self, user):
        if not user.is_authenticated:
            return None
        return self.participants.filter(player=user).first()

    def mvp_winners(self):
        """Players with the most MVP votes, once voting has closed. Ties share the award."""
        if not self.voting_closed():
            return []
        counts = list(self.mvp_votes.values("nominee").annotate(n=Count("pk")).order_by("-n"))
        if not counts:
            return []
        top = counts[0]["n"]
        ids = [c["nominee"] for c in counts if c["n"] == top]
        from accounts.models import User

        return [(user, top) for user in User.objects.filter(pk__in=ids).select_related("profile")]


def checkin_code():
    return secrets.token_urlsafe(9)


class Participant(models.Model):
    class Status(models.TextChoices):
        JOINED = "joined", "مشارك"
        WAITING = "waiting", "قائمة الانتظار"
        LEFT = "left", "انسحب"
        REMOVED = "removed", "استبعده المنظم"

    class Side(models.TextChoices):
        A = "A", "الفريق الأول"
        B = "B", "الفريق الثاني"
        C = "C", "الفريق الثالث"
        D = "D", "الفريق الرابع"

    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="participants")
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="match_entries")
    status = models.CharField("الحالة", max_length=8, choices=Status.choices, default=Status.JOINED)
    queued_at = models.DateTimeField("وقت الانضمام", default=timezone.now)
    side = models.CharField("الفريق في المباراة", max_length=1, choices=Side.choices, blank=True)
    checkin_code = models.CharField(max_length=20, unique=True, default=checkin_code, editable=False)
    checked_in_at = models.DateTimeField("وقت تسجيل الحضور", null=True, blank=True)
    no_show = models.BooleanField("ما حضر", default=False)

    class Meta:
        verbose_name = "مشارك"
        verbose_name_plural = "المشاركون"
        ordering = ["queued_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["match", "player"], name="one_entry_per_match")]

    def __str__(self):
        return f"{self.player} — {self.match}"

    @property
    def is_joined(self):
        return self.status == self.Status.JOINED

    @property
    def is_waiting(self):
        return self.status == self.Status.WAITING

    def waiting_position(self):
        if not self.is_waiting:
            return None
        return self.match.participants.filter(
            status=self.Status.WAITING
        ).filter(Q(queued_at__lt=self.queued_at) | Q(queued_at=self.queued_at, pk__lt=self.pk)).count() + 1


class PlayerRating(models.Model):
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="ratings")
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_given")
    rated = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_received")
    score = models.PositiveSmallIntegerField("التقييم", validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.CharField("تعليق", max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تقييم لاعب"
        verbose_name_plural = "تقييمات اللاعبين"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["match", "rater", "rated"], name="one_rating_per_pair"),
            models.CheckConstraint(condition=~Q(rater=F("rated")), name="no_self_rating"),
            models.CheckConstraint(condition=Q(score__gte=1, score__lte=5), name="player_rating_range"),
        ]

    def __str__(self):
        return f"{self.rater} → {self.rated}: {self.score}"


class MvpVote(models.Model):
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="mvp_votes")
    voter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mvp_votes_given")
    nominee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mvp_votes_received")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "صوت أفضل لاعب"
        verbose_name_plural = "أصوات أفضل لاعب"
        constraints = [
            models.UniqueConstraint(fields=["match", "voter"], name="one_mvp_vote_per_match"),
            models.CheckConstraint(condition=~Q(voter=F("nominee")), name="no_self_mvp_vote"),
        ]

    def __str__(self):
        return f"{self.voter} → {self.nominee}"
