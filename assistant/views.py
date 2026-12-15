from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .agent import AssistantUnavailable, ask
from .models import Conversation

EXAMPLES = [
    "ابحث لي عن مباراة كرة قدم اليوم بالرياض",
    "وش المباريات المتاحة يوم الجمعة؟",
    "أبي ملعب خماسي فاضي بكرة الساعة ٩ بالليل",
    "رشح لي بطولة تناسب فريقي",
    "كيف أرفع تقييمي كلاعب؟",
]


def _current(user):
    """The latest chat, if it was made with the AI configured now (a chat can't switch providers midway)."""
    return Conversation.objects.filter(user=user, provider=settings.ASSISTANT_PROVIDER).first()


@login_required
def chat(request):
    if request.user.is_stadium_owner:
        return redirect("owner:overview")
    conversation = _current(request.user)
    if request.method == "POST":
        question = request.POST.get("question", "").strip()[:600]
        if not question:
            messages.error(request, "اكتب سؤالك.")
            return redirect("assistant:chat")
        if conversation is None or conversation.turns >= settings.ASSISTANT_MAX_TURNS:
            conversation = Conversation(user=request.user, provider=settings.ASSISTANT_PROVIDER)
        try:
            ask(conversation, question)
        except AssistantUnavailable as error:
            messages.error(request, str(error))
            return render(request, "assistant/chat.html", {
                "section": "assistant", "conversation": conversation if conversation.pk else None,
                "examples": EXAMPLES, "draft": question,
            })
        conversation.save()
        return redirect(f"{request.path}#last")
    return render(request, "assistant/chat.html", {
        "section": "assistant", "conversation": conversation, "examples": EXAMPLES,
        "full": conversation is not None and conversation.turns >= settings.ASSISTANT_MAX_TURNS,
    })


@login_required
@require_POST
def reset(request):
    # A new chat starts fresh; old ones are kept for the record but no longer shown.
    Conversation.objects.create(user=request.user, provider=settings.ASSISTANT_PROVIDER)
    return redirect("assistant:chat")
