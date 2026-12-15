from django.conf import settings
from django.db import models

from .render import LAYOUTS, SIZES


class GeneratedPoster(models.Model):
    """A poster an organizer saved. The PNG is stored; ``fingerprint`` is a hash of the event data drawn on it,
    so the studio can warn when the match or tournament changed after the poster was made."""

    class Kind(models.TextChoices):
        MATCH = "match", "مباراة"
        TOURNAMENT = "tournament", "بطولة"

    class Background(models.TextChoices):
        DESIGN = "design", "خلفية التصميم"
        AI = "ai", "خلفية بالذكاء الاصطناعي"

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="posters")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    match = models.ForeignKey("matches.Match", on_delete=models.CASCADE, null=True, blank=True, related_name="posters")
    tournament = models.ForeignKey("tournaments.Tournament", on_delete=models.CASCADE, null=True, blank=True, related_name="posters")
    layout = models.CharField(max_length=12, choices=[(k, v) for k, v in LAYOUTS.items()])
    size = models.CharField(max_length=8, choices=[(k, v[2]) for k, v in SIZES.items()])
    variant = models.PositiveSmallIntegerField(default=0)
    background = models.CharField(max_length=8, choices=Background.choices, default=Background.DESIGN)
    image = models.ImageField(upload_to="posters/%Y/%m/")
    fingerprint = models.CharField(max_length=16)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "بوستر"
        verbose_name_plural = "البوسترات"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(kind="match", match__isnull=False, tournament__isnull=True)
                           | models.Q(kind="tournament", tournament__isnull=False, match__isnull=True)),
                name="poster_has_one_subject",
            ),
        ]

    def __str__(self):
        return f"بوستر {self.get_kind_display()} {self.match or self.tournament}"

    @property
    def subject(self):
        return self.match if self.kind == self.Kind.MATCH else self.tournament
