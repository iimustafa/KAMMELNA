from django.conf import settings
from django.db import models


class Achievement(models.Model):
    """An achievement a player unlocked. The rules live in player/achievements.py (one key per rule); a row is
    written once, when the rule is first met by real records, and never duplicated or taken back."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="achievements")
    key = models.CharField("الإنجاز", max_length=40)
    earned_at = models.DateTimeField("تاريخ تحقيقه", help_text="وقت الحدث اللي فتح الإنجاز (مباراة، نتيجة، بطولة).")
    url = models.CharField("رابط الحدث", max_length=200, blank=True)
    detected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "إنجاز لاعب"
        verbose_name_plural = "إنجازات اللاعبين"
        ordering = ["-earned_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="one_achievement_per_key")]
        indexes = [models.Index(fields=["user", "-earned_at"])]

    def __str__(self):
        return f"{self.user} — {self.key}"

    @property
    def rule(self):
        from .achievements import RULES

        return RULES.get(self.key)
