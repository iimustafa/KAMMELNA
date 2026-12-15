from django.core.files.base import ContentFile
from django.http import Http404
from django.shortcuts import get_object_or_404

from matches.models import Match
from tournaments.models import Tournament

from . import backgrounds
from .data import match_data, tournament_data
from .models import GeneratedPoster
from .render import render


def subject_for(kind, pk):
    if kind == "match":
        return get_object_or_404(Match.objects.with_counts().select_related("stadium", "team"), pk=pk)
    if kind == "tournament":
        return get_object_or_404(Tournament.objects.select_related("stadium", "champion__team"), pk=pk)
    raise Http404("نوع بوستر غير معروف.")


def can_make(subject, user):
    """Posters are made by whoever runs the event: the match or tournament organizer, or staff."""
    return user.is_authenticated and (user.is_staff or subject.organizer_id == user.pk)


def data_for(kind, subject):
    return match_data(subject) if kind == "match" else tournament_data(subject)


def draw(kind, subject, *, size, layout, variant=0, use_ai=False):
    """Returns (png_bytes, data, used_ai)."""
    data = data_for(kind, subject)
    picture = backgrounds.ai_background(_dims(size)) if use_ai else None
    return render(data, size, layout, variant, picture), data, picture is not None


def save(kind, subject, user, *, size, layout, variant=0, use_ai=False):
    png, data, used_ai = draw(kind, subject, size=size, layout=layout, variant=variant, use_ai=use_ai)
    poster = GeneratedPoster(
        created_by=user, kind=kind, layout=layout, size=size, variant=variant, fingerprint=data.fingerprint,
        background=GeneratedPoster.Background.AI if used_ai else GeneratedPoster.Background.DESIGN,
        **{kind: subject},
    )
    poster.image.save(f"{kind}-{subject.pk}-{layout}-{size}.png", ContentFile(png), save=False)
    poster.save()
    return poster, used_ai


def _dims(size):
    from .render import SIZES

    return SIZES[size][:2]
