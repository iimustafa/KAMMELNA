from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .agent import AssistantUnavailable, ask
from .models import Conversation
from .suggestions import follow_ups

EXAMPLES = [
    "ابحث لي عن مباراة كرة قدم اليوم بالرياض",
    "وش المباريات المتاحة يوم الجمعة؟",
    "أبي ملعب خماسي فاضي بكرة الساعة ٩ بالليل",
    "رشح لي بطولة تناسب فريقي",
    "كيف أرفع تقييمي كلاعب؟",
]


def _over_limit(user):
    """Count this question against the player's hourly allowance. True when they've used it up."""
    limit = settings.ASSISTANT_RATE_LIMIT
    if not limit:
        return False
    key = f"assistant:rate:{user.pk}"
    if cache.add(key, 1, timeout=3600):
        return False
    try:
        return cache.incr(key) > limit
    except ValueError:  # expired between add and incr
        cache.set(key, 1, timeout=3600)
        return False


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
        if _over_limit(request.user):
            messages.error(request, "سألت كثير خلال الساعة الأخيرة. ارتاح شوي وارجع اسأل بعد ساعة.")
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
    last = (conversation.transcript[-1] if conversation and conversation.transcript else None) or {}
    full = conversation is not None and conversation.turns >= settings.ASSISTANT_MAX_TURNS
    return render(request, "assistant/chat.html", {
        "section": "assistant", "conversation": conversation, "examples": EXAMPLES, "full": full,
        "follow_ups": follow_ups(last.get("tools")) if last.get("role") == "assistant" and not full else [],
    })


@login_required
@require_POST
def reset(request):
    # A new chat starts fresh; old ones are kept for the record but no longer shown.
    Conversation.objects.create(user=request.user, provider=settings.ASSISTANT_PROVIDER)
    return redirect("assistant:chat")
