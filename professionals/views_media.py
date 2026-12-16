"""Private media, served only after the same checks the pages use (policy.py)."""
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404

from . import media, policy
from .models import CommentaryTest, PortfolioItem, Qualification, Recording, RefereeQuestion

SIZES = {"thumb": "thumb", "preview": "preview", "original": "original"}


def photo(request, pk, size):
    if size not in SIZES:
        raise Http404
    item = get_object_or_404(PortfolioItem.objects.select_related("profile__user", "album"), pk=pk)
    if not policy.can_see_photo(request.user, item, size):
        raise Http404
    field = getattr(item, SIZES[size]) or item.preview
    if not field:
        raise Http404
    return media.serve(field, request, content_type="image/jpeg" if size != "original" else None)


def recording(request, pk):
    item = get_object_or_404(Recording.objects.select_related("user"), pk=pk)
    if not policy.can_hear(request.user, item):
        raise Http404
    return media.serve(item.audio, request, content_type=item.mime or None)


@login_required
def commentary_video(request, pk):
    test = get_object_or_404(CommentaryTest, pk=pk)
    if not (request.user.is_staff or (policy.can_train(request.user) and test.is_ready)):
        raise Http404
    return media.serve(test.video, request)


@login_required
def question_video(request, pk):
    question = get_object_or_404(RefereeQuestion, pk=pk)
    taking = question.answers.filter(attempt__user=request.user).exists()
    if not (request.user.is_staff or taking) or not question.video:
        raise Http404
    return media.serve(question.video, request)


@login_required
def qualification_document(request, pk):
    item = get_object_or_404(Qualification.objects.select_related("profile"), pk=pk)
    if not (request.user.is_staff or request.user.pk == item.profile.user_id):
        raise Http404
    return media.serve(item.document, request)
