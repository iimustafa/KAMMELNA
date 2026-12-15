from django.conf import settings
from django.db import models


class Conversation(models.Model):
    """One chat with the assistant. ``history`` is the exact message list sent to the API (append-only, so earlier
    turns, tool calls and thinking blocks replay unchanged); ``transcript`` is what the player sees."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_chats")
    provider = models.CharField(max_length=20, default="claude")  # history formats differ between providers
    history = models.JSONField(default=list)
    transcript = models.JSONField(default=list)
    turns = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "محادثة المساعد"
        verbose_name_plural = "محادثات المساعد"
        ordering = ["-updated_at"]

    def __str__(self):
        return f"محادثة {self.user} ({self.turns})"
