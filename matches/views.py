import io
import secrets
from datetime import datetime, time, timedelta

import segno
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from bookings.models import Booking
from notifications.services import absolute
from teams.balancer import TEAM_KEYS, TEAM_NAMES, Side, balance_teams, players_from_users, recommendations, score, team_options

from . import services
from .forms import BalanceForm, CancelMatchForm, EditMatchForm, MatchFilterForm, OpenMatchForm, RatePlayerForm
from .models import Match, MvpVote, Participant, PlayerRating


ACTIVE = (Participant.Status.JOINED, Participant.Status.WAITING)


def match_list(request):
    form = MatchFilterForm(request.GET or None)
    now = timezone.now()
    matches = Match.objects.upcoming(now).with_counts().select_related("stadium", "organizer")
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            matches = matches.filter(Q(stadium__district__icontains=data["q"]) | Q(stadium__name__icontains=data["q"]) | Q(title__icontains=data["q"]))
        if data["city"]:
            matches = matches.filter(stadium__city=data["city"])
        if data["size"]:
            matches = matches.filter(stadium__size=data["size"])
        if data["date"]:
            start = timezone.make_aware(datetime.combine(data["date"], time.min))
            matches = matches.filter(start__gte=start, start__lt=start + timedelta(days=1))
        if data["level"]:
            matches = matches.filter(level__in=["any", data["level"]])
        if data["max_fee"] is not None:
            matches = matches.filter(fee__lte=data["max_fee"])
        rows = list(matches.order_by("start"))
        if data["after"]:
            rows = [m for m in rows if timezone.localtime(m.start).hour >= int(data["after"])]
        if data["spots"]:
            rows = [m for m in rows if m.spots_left >= data["spots"]]
    else:
        rows = list(matches.order_by("start"))
    mine = set()
    if request.user.is_authenticated:
        mine = set(Participant.objects.filter(player=request.user, status__in=ACTIVE).values_list("match_id", flat=True))
    page = Paginator(rows, 12).get_page(request.GET.get("page"))
    can_open = request.user.is_authenticated and not request.user.is_stadium_owner
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "matches/list.html", {
        "section": "matches", "form": form, "page": page, "mine": mine, "can_open": can_open, "query": query.urlencode(),
    })


def match_detail(request, pk):
    match = get_object_or_404(Match.objects.select_related("stadium", "organizer", "team", "booking"), pk=pk)
    user = request.user
    entry = match.entry_for(user)
    joined = list(match.joined())
    is_organizer = user.is_authenticated and user.pk == match.organizer_id
    now = timezone.now()
    context = {
        "section": "matches", "match": match, "entry": entry, "joined": joined, "waiting": list(match.waiting()),
        "is_organizer": is_organizer, "now": now,
        "can_join": user.is_authenticated and match.is_open and not match.has_started(now) and not user.is_stadium_owner
                    and (entry is None or entry.status == Participant.Status.LEFT),
        "can_leave": entry is not None and entry.status in ACTIVE and not is_organizer and not match.has_started(now) and match.is_open,
        "show_qr": entry is not None and entry.is_joined and match.is_open and not match.has_ended(now),
        "sides": [(name, [p for p in joined if p.side == key]) for key, name in zip(TEAM_KEYS, TEAM_NAMES)
                  if any(p.side == key for p in joined)],
        "can_manage": is_organizer and match.is_open and not match.has_started(now),
        "cancel_form": CancelMatchForm(),
    }
    if entry and entry.is_joined and not entry.no_show and match.voting_open(now):
        rated = set(PlayerRating.objects.filter(match=match, rater=user).values_list("rated_id", flat=True))
        context["to_rate"] = [p for p in joined if p.player_id != user.pk and not p.no_show and p.player_id not in rated]
        context["rate_form"] = RatePlayerForm()
        context["my_vote"] = MvpVote.objects.filter(match=match, voter=user).select_related("nominee").first()
        context["vote_choices"] = [p for p in joined if p.player_id != user.pk and not p.no_show]
        context["can_vote"] = True
    if match.voting_closed(now):
        context["voting_closed"] = True
        context["mvp"] = match.mvp_winners()
        context["votes"] = MvpVote.objects.filter(match=match).count()
    return render(request, "matches/detail.html", context)


@login_required
def match_qr(request, pk):
    """The player's own check-in code as an SVG image."""
    match = get_object_or_404(Match, pk=pk)
    entry = get_object_or_404(Participant, match=match, player=request.user, status=Participant.Status.JOINED)
    url = absolute(f"/matches/{match.pk}/checkin/{entry.checkin_code}/")
    buffer = io.BytesIO()
    segno.make(url, error="m").save(buffer, kind="svg", scale=6, dark="#07060B", light="#FFFFFF", border=2)
    return HttpResponse(buffer.getvalue(), content_type="image/svg+xml")


@login_required
def checkin(request, pk, code):
    match = get_object_or_404(Match.objects.select_related("stadium"), pk=pk)
    if request.user.pk != match.organizer_id and not request.user.is_staff:
        messages.info(request, "هالرمز يقراه منظم المباراة عشان يسجّل حضورك.")
        return redirect(match)
    if request.method == "POST":
        try:
            entry = services.check_in(match, code, by=request.user)
        except services.MatchError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"تم تسجيل حضور {entry.player}.")
        return redirect(match)
    entry = match.participants.filter(checkin_code=code).select_related("player", "player__profile").first()
    return render(request, "matches/checkin.html", {"section": "matches", "match": match, "entry": entry})


@login_required
def open_match(request, reference):
    booking = get_object_or_404(Booking.objects.select_related("stadium"), reference=reference, player=request.user)
    if request.method == "POST":
        form = OpenMatchForm(request.POST, user=request.user, booking=booking)
        if form.is_valid():
            try:
                match = services.open_match(booking=booking, by=request.user, **form.cleaned_data)
            except services.MatchError as error:
                messages.error(request, str(error))
            else:
                messages.success(request, "فتحت المباراة! شاركها مع ربعك عشان يكملون العدد.")
                return redirect(match)
    else:
        form = OpenMatchForm(user=request.user, booking=booking)
    return render(request, "matches/open.html", {"section": "matches", "form": form, "booking": booking})


@login_required
def choose_booking(request):
    bookings = services.bookable_for_match(request.user)
    return render(request, "matches/choose.html", {"section": "matches", "bookings": bookings})


def _action(request, pk, func, success):
    match = get_object_or_404(Match, pk=pk)
    try:
        result = func(match, request.user)
    except services.MatchError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success(result) if callable(success) else success)
    return redirect(match)


@login_required
@require_POST
def join(request, pk):
    return _action(request, pk, services.join_match, lambda e: "تم! أنت من اللاعبين. رمز حضورك تحت." if e.is_joined
                   else f"المباراة مكتملة، دخلت قائمة الانتظار (ترتيبك {e.waiting_position()}).")


@login_required
@require_POST
def leave(request, pk):
    return _action(request, pk, services.leave_match, "انسحبت من المباراة.")


@login_required
@require_POST
def rate(request, pk):
    match = get_object_or_404(Match, pk=pk)
    form = RatePlayerForm(request.POST)
    if form.is_valid():
        rated = get_object_or_404(User, pk=form.cleaned_data["player"])
        try:
            services.rate_player(match, rater=request.user, rated=rated, score=form.cleaned_data["score"], comment=form.cleaned_data["comment"])
        except services.MatchError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"وصل تقييمك لـ{rated.first_name or rated}.")
    else:
        messages.error(request, "اختر تقييم من ١ إلى ٥.")
    return redirect(f"{match.get_absolute_url()}#after")


@login_required
@require_POST
def vote(request, pk):
    match = get_object_or_404(Match, pk=pk)
    nominee = get_object_or_404(User, pk=request.POST.get("nominee") or 0)
    try:
        services.vote_mvp(match, voter=request.user, nominee=nominee)
    except services.MatchError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "وصل صوتك! النتيجة تطلع بعد ما يقفل التصويت.")
    return redirect(f"{match.get_absolute_url()}#after")


@login_required
def edit_match(request, pk):
    match = get_object_or_404(Match.objects.select_related("stadium"), pk=pk)
    if request.user.pk != match.organizer_id:
        raise PermissionDenied("تعديل المباراة للمنظم بس.")
    form = EditMatchForm(request.POST or None, instance=Match.objects.get(pk=pk))
    if request.method == "POST" and form.is_valid():
        try:
            _, promoted = services.update_match(match, by=request.user, **form.cleaned_data)
        except services.MatchError as error:
            messages.error(request, str(error))
        else:
            extra = f" وانضم {len(promoted)} من قائمة الانتظار." if promoted else ""
            messages.success(request, "انحفظت تعديلات المباراة." + extra)
            return redirect(match)
    return render(request, "matches/edit.html", {"section": "matches", "form": form, "match": match})


@login_required
@require_POST
def cancel(request, pk):
    match = get_object_or_404(Match, pk=pk)
    form = CancelMatchForm(request.POST)
    reason = form.cleaned_data["reason"] if form.is_valid() else ""
    try:
        services.organizer_cancel(match, by=request.user, reason=reason)
    except services.MatchError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "انلغت المباراة وبلّغنا اللاعبين. حجز الملعب باقي باسمك، وتقدر تفتحه كمباراة من جديد.")
    return redirect(match)


@login_required
@require_POST
def remove(request, pk, entry_pk):
    match = get_object_or_404(Match, pk=pk)
    entry = get_object_or_404(Participant.objects.select_related("player"), pk=entry_pk, match=match)
    try:
        services.remove_player(match, entry, by=request.user)
    except services.MatchError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"شلت {entry.player} من المباراة.")
    return redirect(f"{match.get_absolute_url()}#players")


@login_required
@require_POST
def no_show(request, pk, entry_pk):
    match = get_object_or_404(Match, pk=pk)
    entry = get_object_or_404(Participant, pk=entry_pk, match=match)
    try:
        services.mark_no_show(match, entry, by=request.user, absent=request.POST.get("absent") == "1")
    except services.MatchError as error:
        messages.error(request, str(error))
    return redirect(f"{match.get_absolute_url()}#players")


@login_required
def balance_view(request, pk):
    """The smart team balancer for a match.

    The organizer generates a split, can regenerate it, move players by hand and reset it. The working split is a
    draft kept in their session; nothing reaches the database until they press "confirm". Players of the match
    see the confirmed teams, or a read-only suggestion before that.
    """
    match = get_object_or_404(Match.objects.select_related("stadium"), pk=pk)
    entries = list(match.joined())
    user = request.user
    is_manager = services.can_manage_sides(match, user)
    if not is_manager and not any(e.player_id == user.pk for e in entries):
        raise PermissionDenied("الموزّع لمنظم المباراة ولاعبيها.")
    by_user = {e.player_id: e for e in entries}
    players = players_from_users([e.player for e in entries], key=lambda u: by_user[u.pk].pk)
    by_key = {p.key: p for p in players}
    options = team_options(len(players))
    session_key = f"balance:{match.pk}"
    draft = request.session.get(session_key)
    if draft and sorted(k for group in draft["groups"] for k in group) != sorted(by_key):
        request.session.pop(session_key, None)  # someone joined or left since: the draft no longer fits
        if draft and request.method == "GET" and is_manager:
            messages.info(request, "قائمة اللاعبين تغيّرت، فوزّعنا الفرق من جديد.")
        draft = None

    if request.method == "POST":
        if not is_manager:
            raise PermissionDenied("توزيع الفرق يعتمده منظم المباراة.")
        if not match.is_open:
            messages.error(request, "هالمباراة انلغت.")
            return redirect(match)
        action = request.POST.get("action")
        form = BalanceForm(request.POST)
        priority = form.cleaned_data["priority"] if form.is_valid() else "level"
        if action in ("generate", "regenerate") and options:
            teams = int(request.POST.get("teams") or 2)
            teams = teams if teams in options else options[0]
            seed = secrets.randbelow(1_000_000) if action == "regenerate" else None
            sides = balance_teams(players, teams, priority, seed)
            request.session[session_key] = {"teams": teams, "priority": priority, "groups": [[p.key for p in s.players] for s in sides]}
        elif action == "move" and draft:
            try:
                entry, target = int(request.POST.get("entry")), int(request.POST.get("to"))
            except (TypeError, ValueError):
                entry, target = None, -1
            if entry in by_key and 0 <= target < len(draft["groups"]):
                groups = [[k for k in group if k != entry] for group in draft["groups"]]
                groups[target].append(entry)
                if all(groups):
                    request.session[session_key] = {**draft, "groups": groups}
                else:
                    messages.error(request, "ما يصير فريق بدون لاعبين.")
        elif action == "reset":
            request.session.pop(session_key, None)
            services.clear_sides(match, by=user)
            messages.success(request, "مسحنا التوزيع. الفرق ما عادت تطلع في صفحة المباراة.")
        elif action == "confirm" and draft:
            split = {k: TEAM_KEYS[i] for i, group in enumerate(draft["groups"]) for k in group}
            try:
                services.save_sides(match, split, by=user)
            except services.MatchError as error:
                messages.error(request, str(error))
            else:
                request.session.pop(session_key, None)
                messages.success(request, "اعتمدنا التوزيع، وصار يطلع لكل اللاعبين في صفحة المباراة.")
                return redirect(f"{match.get_absolute_url()}#sides")
        return redirect("matches:balance", pk=match.pk)

    confirmed = bool(entries) and all(e.side for e in entries)
    state, sides = "", []
    if draft:
        state = "draft"
        sides = [Side(TEAM_NAMES[i], [by_key[k] for k in group], TEAM_KEYS[i]) for i, group in enumerate(draft["groups"])]
    elif confirmed:
        state = "confirmed"
        keys = [key for key in TEAM_KEYS if any(e.side == key for e in entries)]
        sides = [Side(TEAM_NAMES[TEAM_KEYS.index(key)], [by_key[e.pk] for e in entries if e.side == key], key) for key in keys]
    elif options:
        state = "suggested"  # the organizer's first view or a player's preview; not saved anywhere
        sides = balance_teams(players, 2)
    for side in sides:
        side.sort()
    waiting = players_from_users([w.player for w in match.waiting()])
    return render(request, "matches/balance.html", {
        "section": "matches", "match": match, "count": len(entries), "state": state, "sides": sides,
        "score": score(sides) if sides else None, "tips": recommendations(sides, waiting) if sides else [],
        "is_manager": is_manager and match.is_open, "options": options,
        "teams": (draft or {}).get("teams", len(sides) or 2), "priority": (draft or {}).get("priority", "level"),
        "form": BalanceForm(initial={"priority": (draft or {}).get("priority", "level")}),
    })