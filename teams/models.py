from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

from accounts.models import SAUDI_CITIES


class Team(models.Model):
    name = models.CharField("اسم الفريق", max_length=60, unique=True, error_messages={"unique": "فيه فريق بهالاسم، اختر اسم ثاني."})
    city = models.CharField("المدينة", max_length=60, choices=[(c, c) for c in SAUDI_CITIES])
    captain = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="captained_teams", verbose_name="القائد")
    description = models.TextField("نبذة عن الفريق", max_length=500, blank=True)
    logo = models.ImageField("شعار الفريق", upload_to="teams/", blank=True)
    is_open = models.BooleanField("أي لاعب يقدر ينضم بدون دعوة", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "فريق"
        verbose_name_plural = "الفرق"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("teams:detail", args=[self.pk])

    @property
    def initials(self):
        return "".join(w[0] for w in self.name.split()[:2]) or "ف"

    def is_member(self, user):
        return user.is_authenticated and self.memberships.filter(player=user).exists()

    def is_captain(self, user):
        return user.is_authenticated and user.pk == self.captain_id


class Membership(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="memberships")
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="team_memberships")
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "عضوية فريق"
        verbose_name_plural = "عضويات الفرق"
        ordering = ["joined_at"]
        constraints = [models.UniqueConstraint(fields=["team", "player"], name="one_membership_per_team")]

    def __str__(self):
        return f"{self.player} في {self.team}"


class Invite(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "بانتظار الرد"
        ACCEPTED = "accepted", "مقبولة"
        DECLINED = "declined", "مرفوضة"
        CANCELLED = "cancelled", "ملغية"

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="invites")
    invited = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="team_invites")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "دعوة فريق"
        verbose_name_plural = "دعوات الفرق"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["team", "invited"], condition=Q(status="pending"), name="one_pending_invite"),
        ]

    def __str__(self):
        return f"دعوة {self.invited} إلى {self.team}"
