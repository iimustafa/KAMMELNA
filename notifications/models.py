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
        TOURNAMENT = "tournament", "البطولات"
        SERVICE = "service", "السوق الرياضي"
        SCOUT = "scout", "الكشافين"

    ICONS = {
        "booking": "▦", "match": "⚽", "waitlist": "⏫", "reminder": "⏰", "team": "◉",
        "rating": "★", "mvp": "♛", "tournament": "🏆", "service": "✦", "scout": "◎",
    }

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField("النوع", max_length=12, choices=Kind.choices)
    title = models.CharField("العنوان", max_length=140)
    body = models.CharField("التفاصيل", max_length=400, blank=True)
    url = models.CharField("الرابط", max_length=200, blank=True)
    # Same key for the same user means the same event: a reminder or a nomination is sent once.
    key = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        verbose_name = "إشعار"
        verbose_name_plural = "الإشعارات"
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["user", "read_at"])]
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
