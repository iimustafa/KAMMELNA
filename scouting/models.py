"""Scouts and talent discovery.

The scout role is an add-on to any account (except stadium owners): a user is a scout when they have an active
ScoutProfile. Players stay hidden from scouts until they opt in with PlayerPrivacy, and every piece a scout may see
(stats, upcoming matches, sessions, venues, contact) is a separate switch the player controls.
"""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from accounts.models import SAUDI_CITIES, Profile

USER = settings.AUTH_USER_MODEL


class ScoutProfile(models.Model):
    class Verification(models.TextChoices):
        UNVERIFIED = "unverified", "غير موثّق"
        PENDING = "pending", "طلب التوثيق قيد المراجعة"
        VERIFIED = "verified", "كشّاف موثّق"
        REJECTED = "rejected", "طلب التوثيق مرفوض"

    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="scout_profile")
    display_name = models.CharField("الاسم اللي يظهر للاعبين", max_length=80)
    organization = models.CharField("النادي أو الجهة", max_length=120, blank=True)
    academy = models.CharField("الأكاديمية (لو فيه)", max_length=120, blank=True)
    city = models.CharField("المدينة", max_length=60, blank=True, choices=[(c, c) for c in SAUDI_CITIES])
    country = models.CharField("الدولة", max_length=60, default="السعودية")
    positions = models.JSONField("المراكز اللي تدوّرها", default=list, blank=True)
    age_groups = models.JSONField("الفئات العمرية", default=list, blank=True)
    experience = models.TextField("خبرتك في الكشف عن المواهب", max_length=800, blank=True)
    bio = models.TextField("نبذة", max_length=500, blank=True)
    verification = models.CharField(max_length=12, choices=Verification.choices, default=Verification.UNVERIFIED)
    verification_note = models.CharField("ملاحظة التوثيق", max_length=250, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_active = models.BooleanField("الدور مفعّل", default=True)
    # The scout's own alert preferences.
    notify_activities = models.BooleanField("نبهني لما لاعب أتابعه ينضم لمباراة أو يحجز حصة", default=True)
    notify_reminders = models.BooleanField("ذكّرني قبل نشاطات اللاعبين اللي أتابعهم", default=True)
    notify_sms = models.BooleanField("وصلني تنبيهات النشاطات برسالة نصية", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ملف كشّاف"
        verbose_name_plural = "ملفات الكشافين"

    def __str__(self):
        return self.display_name

    @property
    def is_verified(self):
        return self.verification == self.Verification.VERIFIED


class PlayerPrivacy(models.Model):
    """What a player shares with scouts. Everything is off until the player turns it on."""

    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="scout_privacy")
    discoverable = models.BooleanField("أظهر ملفي في اكتشاف المواهب", default=False)
    show_passport = models.BooleanField("الكشافين يشوفون جواز اللاعب حقي", default=True)
    show_stats = models.BooleanField("الكشافين يشوفون أرقامي (المباريات، التقييم، أفضل لاعب)", default=True)
    share_matches = models.BooleanField("الكشافين يشوفون مبارياتي الجاية وينبّهون فيها", default=False)
    share_sessions = models.BooleanField("الكشافين يشوفون حجوزات الملاعب المؤكدة حقتي (تمارين)", default=False)
    share_venue = models.BooleanField("أظهر اسم الملعب ومكانه في النشاطات اللي أشاركها", default=False)
    accept_contact = models.BooleanField("أستقبل طلبات تواصل من الكشافين", default=True)
    accept_trials = models.BooleanField("أستقبل دعوات تجارب أداء", default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "خصوصية اللاعب مع الكشافين"
        verbose_name_plural = "خصوصية اللاعبين مع الكشافين"

    def __str__(self):
        return f"خصوصية {self.user}"


class ScoutBlock(models.Model):
    player = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="blocked_scouts")
    scout = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="blocked_by_players")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "كشّاف محظور"
        verbose_name_plural = "كشافين محظورين"
        constraints = [models.UniqueConstraint(fields=["player", "scout"], name="one_block_per_pair")]


class Watchlist(models.Model):
    scout = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="watchlists")
    name = models.CharField("اسم القائمة", max_length=60)
    description = models.CharField("وصف", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "قائمة متابعة"
        verbose_name_plural = "قوائم المتابعة"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["scout", "name"], name="unique_watchlist_name",
                                               violation_error_message="عندك قائمة بهالاسم.")]

    def __str__(self):
        return self.name


class WatchEntry(models.Model):
    class Priority(models.TextChoices):
        HIGH = "high", "عالية"
        MEDIUM = "medium", "متوسطة"
        LOW = "low", "منخفضة"

    watchlist = models.ForeignKey(Watchlist, on_delete=models.CASCADE, related_name="entries")
    player = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    priority = models.CharField("الأولوية", max_length=6, choices=Priority.choices, default=Priority.MEDIUM)
    notes = models.CharField("ملاحظة سريعة (خاصة فيك)", max_length=300, blank=True)
    notify = models.BooleanField("نبهني بنشاطاته", default=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "لاعب في قائمة"
        verbose_name_plural = "لاعبين في القوائم"
        ordering = ["-added_at"]
        constraints = [models.UniqueConstraint(fields=["watchlist", "player"], name="player_once_per_watchlist")]


class ScoutingNote(models.Model):
    """A scout's private evaluation. Never shown to anyone else and never touches the player's public rating."""

    scout = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="scouting_notes")
    player = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    title = models.CharField("العنوان", max_length=120)
    technical = models.PositiveSmallIntegerField("المهارة الفنية", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    tactical = models.PositiveSmallIntegerField("الوعي التكتيكي", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    physical = models.PositiveSmallIntegerField("اللياقة البدنية", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    strengths = models.TextField("نقاط القوة", max_length=1000, blank=True)
    improvements = models.TextField("وش يحتاج يطوّر", max_length=1000, blank=True)
    assessment = models.TextField("التقييم العام", max_length=1500, blank=True)
    priority = models.CharField("الأولوية", max_length=6, choices=WatchEntry.Priority.choices, default=WatchEntry.Priority.MEDIUM)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ملاحظة كشّاف"
        verbose_name_plural = "ملاحظات الكشافين"
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["scout", "player"])]


class ActivityAlert(models.Model):
    """One activity alert sent to one scout. Unique per event, so nothing is sent twice, and it records who was
    told about an activity, so only they hear when it's cancelled."""

    class Kind(models.TextChoices):
        MATCH = "match", "مباراة"
        SESSION = "session", "حجز ملعب"

    class Event(models.TextChoices):
        NEW = "new", "نشاط جديد"
        CANCELLED = "cancelled", "انلغى"
        REMINDER = "reminder", "تذكير"

    scout = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="scout_alerts")
    player = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    object_id = models.PositiveIntegerField()  # the match or booking
    event = models.CharField(max_length=10, choices=Event.choices)
    hours_before = models.PositiveSmallIntegerField(default=0)  # reminders only
    starts_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تنبيه نشاط"
        verbose_name_plural = "تنبيهات النشاطات"
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["scout", "player", "kind", "object_id", "event", "hours_before"],
                                               name="one_alert_per_event")]
        indexes = [models.Index(fields=["kind", "object_id"])]


class ScoutRequest(models.Model):
    """A contact request or a trial invitation from a scout to a player. The player's phone and email are never
    shared; the scout leaves their own way to be reached, and the player decides."""

    class Kind(models.TextChoices):
        CONTACT = "contact", "طلب تواصل"
        TRIAL = "trial", "دعوة تجربة أداء"

    class TrialType(models.TextChoices):
        CLUB = "club", "تجربة نادي"
        ACADEMY = "academy", "تجربة أكاديمية"
        TRAINING = "training", "حصة تدريبية"
        ASSESSMENT = "assessment", "تقييم مواهب"

    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار الرد"
        ACCEPTED = "accepted", "مقبول"
        DECLINED = "declined", "مرفوض"
        CANCELLED = "cancelled", "ملغي"
        EXPIRED = "expired", "انتهى"

    scout = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="scout_requests_sent")
    player = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="scout_requests")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    organization = models.CharField("الجهة", max_length=120, blank=True)
    reason = models.CharField("سبب التواصل", max_length=160, blank=True)
    message = models.TextField("الرسالة", max_length=1500)
    scout_contact = models.CharField("كيف يتواصل معك اللاعب لو قبل", max_length=160,
                                     help_text="إيميل أو رقم العمل. ما نعطيك رقم اللاعب، هو اللي يتواصل.")
    trial_type = models.CharField("نوع الدعوة", max_length=12, choices=TrialType.choices, blank=True)
    title = models.CharField("عنوان الفرصة", max_length=120, blank=True)
    proposed_at = models.DateTimeField("الموعد المقترح", null=True, blank=True)
    venue = models.CharField("المكان", max_length=160, blank=True)
    instructions = models.TextField("تعليمات إضافية", max_length=800, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    reported = models.BooleanField(default=False)
    report_reason = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "طلب كشّاف"
        verbose_name_plural = "طلبات الكشافين"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["scout", "player", "kind"], condition=Q(status="pending"),
                                    name="one_pending_request_per_kind"),
        ]


class ScoutAuditLog(models.Model):
    class Action(models.TextChoices):
        ROLE_ON = "role_on", "فعّل دور الكشّاف"
        VERIFY_REQUEST = "verify_request", "طلب توثيق"
        VERIFIED = "verified", "توثيق كشّاف"
        REJECTED = "rejected", "رفض توثيق"
        PRIVACY = "privacy", "تغيير خصوصية"
        BLOCK = "block", "حظر كشّاف"
        UNBLOCK = "unblock", "فك حظر"
        WATCHLIST = "watchlist", "تعديل قائمة متابعة"
        REQUEST = "request", "طلب تواصل أو دعوة"
        RESPONSE = "response", "رد على طلب"
        REPORT = "report", "بلاغ"
        DENIED = "denied", "محاولة وصول مرفوضة"

    actor = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, related_name="+")
    action = models.CharField(max_length=16, choices=Action.choices)
    target = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    detail = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "سجل الكشافين"
        verbose_name_plural = "سجل الكشافين"
        ordering = ["-created_at"]


POSITIONS = Profile.Position.choices
AGE_GROUPS = [("18-21", "١٨–٢١"), ("22-25", "٢٢–٢٥"), ("26-30", "٢٦–٣٠"), ("31+", "٣١ وفوق")]
