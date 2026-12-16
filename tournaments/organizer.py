"""What a tournament organizer's dashboard shows: their tournaments and everything waiting on them."""
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from professionals.models import ProRequest

from .models import Entry, Fixture, Tournament

Status = Tournament.Status
OVER = (Status.FINISHED, Status.CANCELLED)


def dashboard(user, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    mine = Tournament.objects.filter(organizer=user).annotate(
        teams=Count("entries", filter=Q(entries__status=Entry.Status.APPROVED), distinct=True),
        waiting=Count("entries", filter=Q(entries__status=Entry.Status.PENDING), distinct=True),
    )
    active = list(mine.exclude(status__in=OVER).order_by("starts_on", "pk"))
    past = list(mine.filter(status__in=OVER).order_by("-starts_on", "-pk")[:5])

    games = Fixture.objects.filter(tournament__organizer=user, home__isnull=False, away__isnull=False, is_bye=False) \
        .exclude(tournament__status__in=OVER).select_related("tournament", "home__team", "away__team")
    overdue = list(games.filter(status__in=(Fixture.Status.SCHEDULED, Fixture.Status.ABANDONED), scheduled_at__lt=now)
                   .order_by("scheduled_at")[:8])
    unscheduled = games.filter(status=Fixture.Status.SCHEDULED, scheduled_at__isnull=True).count()
    upcoming = list(games.filter(status=Fixture.Status.SCHEDULED, scheduled_at__gte=now).order_by("scheduled_at")[:6])

    crew = ProRequest.objects.filter(requester=user, tournament__isnull=False)
    to_rate = list(crew.filter(status=ProRequest.Status.COMPLETED, review__isnull=True).select_related("profile", "tournament")[:6])
    to_finish = list(crew.filter(status=ProRequest.Status.ACCEPTED, starts_at__lt=now).select_related("profile", "tournament")[:6])

    return {
        "active": active,
        "past": past,
        "pending_entries": sum(t.waiting for t in active),
        "closing_soon": [t for t in active if t.status == Status.OPEN and today <= t.registration_closes <= today + timedelta(days=3)],
        "drafts": [t for t in active if t.status == Status.DRAFT],
        "overdue": overdue,
        "unscheduled": unscheduled,
        "upcoming": upcoming,
        "crew_confirmed": crew.filter(status__in=(ProRequest.Status.ACCEPTED, ProRequest.Status.COMPLETED)).count(),
        "crew_waiting": crew.filter(status=ProRequest.Status.PENDING).count(),
        "to_rate": to_rate,
        "to_finish": to_finish,
    }
