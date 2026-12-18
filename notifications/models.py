from django.conf import settings
from django.db import models
from django.db.models import Q


class NotificationQuerySet(models.QuerySet):
    def unread(self):
        return self.filter(read_at__isnull=True)


class Notification(models.Model):
    class Kind(models.TextChoices):
        BOOKING = "booking", "الحجوزات"
        MATCH = "match", "المباريات"
        WAITLIST = "waitlist", "قائمة الانتظار"
        REMINDER = "reminder", "تذكير"
        TEAM = "team", "الفرق"
        RATING = "rating", "التقييمات"
        MVP = "mvp", "أفضل لاعب"
        ACHIEVEMENT = "achievement", "الإنجازات"
        TOURNAMENT = "tournament", "البطولات"
        SERVICE = "service", "السوق الرياضي"
        SCOUT = "scout", "الكشافين"
        PRO = "pro", "طاقم المباريات"
        STADIUM = "stadium", "ملاعبي"
        PLATFORM = "platform", "إعلانات تقسيمة"
        ADMIN = "admin", "الإدارة"
        SECURITY = "security", "أمان الحساب"

    ICONS = {
        "booking": "▦", "match": "⚽", "waitlist": "⏫", "reminder": "⏰", "team": "◉",
        "rating": "★", "mvp": "♛", "achievement": "🏅", "tournament": "🏆", "service": "✦", "scout": "◎", "pro": "✪",
        "stadium": "▣", "platform": "✺", "admin": "⚑", "security": "⛨",
    }

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField("النوع", max_length=12, choices=Kind.choices)
    title = models.CharField("العنوان", max_length=140)
    body = models.CharField("التفاصيل", max_length=400, blank=True)
    url = models.CharField("الرابط", max_length=200, blank=True)
    # Same key for the same user means the same event: a reminder or a nomination is sent once.
    key = models.CharField(max_length=80, blank=True)
    # What happened, e.g. "match.joined" (for filtering and the push tag), and small extra facts about it.
    event = models.CharField("الحدث", max_length=40, blank=True)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        verbose_name = "إشعار"
        verbose_name_plural = "الإشعارات"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["user", "read_at"]),
            models.Index(fields=["user", "-created_at"], name="notification_user_recent"),
            models.Index(fields=["user", "kind", "-created_at"], name="notification_user_kind"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], condition=~Q(key=""), name="unique_notification_key"),
        ]

    def __str__(self):
        return self.title

    @property
    def icon(self):
        return self.ICONS.get(self.kind, "•")

    @property
    def is_read(self):
        return self.read_at is not None

    @property
    def details(self):
        return (self.data or {}).get("details") or []

    @property
    def category(self):
        from .categories import of_kind, worded

        return worded(of_kind(self.kind), self.user)


class NotificationPreference(models.Model):
    """What a user wants to hear about, and how. Missing entries mean the defaults: every category that is
    relevant to the account is on, in the app and as a push; email follows the account's email setting."""

    REMIND_CHOICES = [(0, "بدون تذكير"), (1, "قبلها بساعة"), (3, "قبلها بـ٣ ساعات"), (24, "قبلها بيوم")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_prefs")
    # {"matches": {"on": true, "push": true, "email": false}, ...}; only what the user changed.
    channels = models.JSONField(default=dict, blank=True)
    quiet_start = models.TimeField("بداية وقت الهدوء", null=True, blank=True)
    quiet_end = models.TimeField("نهاية وقت الهدوء", null=True, blank=True)
    remind_hours = models.PositiveSmallIntegerField("التذكير قبل المواعيد", choices=REMIND_CHOICES, default=3)
    push_preview = models.BooleanField("اعرض تفاصيل الإشعار على شاشة القفل والساعة", default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تفضيلات الإشعارات"
        verbose_name_plural = "تفضيلات الإشعارات"

    def __str__(self):
        return str(self.user)


class PushSubscription(models.Model):
    """One browser or Home Screen app that agreed to receive push notifications for this user."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.URLField(max_length=600, unique=True)
    p256dh = models.CharField(max_length=120)
    auth = models.CharField(max_length=40)
    label = models.CharField("الجهاز", max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    failures = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "جهاز تنبيهات"
        verbose_name_plural = "أجهزة التنبيهات"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"], name="push_user_recent")]

    def __str__(self):
        return f"{self.user} · {self.label or 'جهاز'}"
