from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .agent import AssistantUnavailable, ask
from .models import Conversation
from .suggestions import follow_ups
from .tools import audience

EXAMPLES = [
    "ابحث لي عن مباراة كرة قدم اليوم بالرياض",
    "وش المباريات المتاحة يوم الجمعة؟",
    "أبي ملعب خماسي فاضي بكرة الساعة ٩ بالليل",
    "رشح لي بطولة تناسب فريقي",
    "كيف أرفع تقييمي كلاعب؟",
]
ORGANIZER_EXAMPLES = [
    "وش ينتظرني في بطولاتي؟",
    "أبي ٣ حكام في الرياض لبطولتي",
    "رشح لي معلق ومصور لبطولة الخماسي",
    "وش المباريات اللي تنتظر نتيجتها؟",
    "كيف أعتمد القرعة وأحدد مواعيد المباريات؟",
]


PROVIDER_EXAMPLES = [
    "وش الطلبات اللي تنتظر ردي؟",
    "وش حجوزاتي هالأسبوع؟",
    "كم يسعّرون المصورين في الرياض؟",
    "وش رأي العملاء فيني؟",
    "متى يتأكد الحجز وكيف أرسل عرض سعر؟",
]


def _examples(user):
    return {"organizer": ORGANIZER_EXAMPLES, "provider": PROVIDER_EXAMPLES}.get(audience(user), EXAMPLES)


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
    """The latest chat, if it was made with the AI configured now (a chat can't switch providers midway)
    and only used tools this account still has (an account that became an organizer starts a fresh chat)."""
    from .tools import tools_for

    conversation = Conversation.objects.filter(user=user, provider=settings.ASSISTANT_PROVIDER).first()
    if conversation is not None:
        names = {tool["name"] for tool in tools_for(user)}
        if any(set(turn.get("tools") or ()) - names for turn in conversation.transcript):
            return None
    return conversation


def _fetched(request):
    """The floating chat window talks to these views with fetch and swaps in the returned fragment."""
    return request.headers.get("X-Requested-With") == "fetch"


def _context(request, conversation, **extra):
    last = (conversation.transcript[-1] if conversation and conversation.transcript else None) or {}
    full = conversation is not None and conversation.turns >= settings.ASSISTANT_MAX_TURNS
    return {
        "section": "assistant", "conversation": conversation if conversation is None or conversation.pk else None,
        "examples": _examples(request.user), "full": full,
        "follow_ups": follow_ups(last.get("tools"), audience=audience(request.user))
                      if last.get("role") == "assistant" and not full else [],
        **extra,
    }


def _reply(request, conversation, **extra):
    if _fetched(request):
        return render(request, "assistant/_conversation.html", _context(request, conversation, widget=True, **extra))
    return render(request, "assistant/chat.html", _context(request, conversation, **extra))


@login_required
def chat(request):
    if request.user.is_stadium_owner:
        return redirect("owner:overview")
    conversation = _current(request.user)
    if request.method == "POST":
        question = request.POST.get("question", "").strip()[:600]
        if not question:
            return _reply(request, conversation, error="اكتب سؤالك.")
        if _over_limit(request.user):
            return _reply(request, conversation, error="سألت كثير خلال الساعة الأخيرة. ارتاح شوي وارجع اسأل بعد ساعة.", draft=question)
        if conversation is None or conversation.turns >= settings.ASSISTANT_MAX_TURNS:
            conversation = Conversation(user=request.user, provider=settings.ASSISTANT_PROVIDER)
        try:
            ask(conversation, question)
        except AssistantUnavailable as error:
            return _reply(request, conversation, error=str(error), draft=question)
        conversation.save()
        if _fetched(request):
            return _reply(request, conversation)
        return redirect(f"{request.path}#last")
    return _reply(request, conversation)


@login_required
def panel(request):
    """The current chat as a fragment, for the floating chat window."""
    if request.user.is_stadium_owner:
        return HttpResponseForbidden()
    return render(request, "assistant/_conversation.html", _context(request, _current(request.user), widget=True))


@login_required
@require_POST
def reset(request):
    # A new chat starts fresh; old ones are kept for the record but no longer shown.
    conversation = Conversation.objects.create(user=request.user, provider=settings.ASSISTANT_PROVIDER)
    if _fetched(request):
        return _reply(request, conversation)
    return redirect("assistant:chat")
