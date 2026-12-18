from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Case, Count, Q, Value, When
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import SAUDI_CITIES, Profile, User
from accounts.permissions import not_for_organizers, not_for_owners_or_scouts
from tournaments.models import Entry
from tournaments.services import team_history, upcoming_for_team
from tournaments.stats import team_record

from . import services
from .balancer import balance, players_from_users
from .forms import InviteForm, TeamForm
from .models import Invite, Membership, Sport, Team

__all__ = ["TeamForm", "InviteForm"]  # kept importable from here

ROLE_ORDER = Case(When(role="captain", then=Value(0)), When(role="vice", then=Value(1)), default=Value(2))


def _visible(request, pk):
    """The team, or 404 when it's private and the user isn't in it (a private team doesn't reveal it exists)."""
    team = get_object_or_404(Team.objects.select_related("captain"), pk=pk)
    if not team.can_view(request.user):
        raise Http404
    return team


@not_for_organizers
@login_required
def my_teams(request):
    teams = list(Team.objects.filter(memberships__player=request.user).annotate(members=Count("memberships", distinct=True))
                 .select_related("captain"))
    roles = dict(Membership.objects.filter(player=request.user).values_list("team_id", "role"))
    for team in teams:
        team.my_role = roles.get(team.pk)
    invites = Invite.objects.filter(invited=request.user, status=Invite.Status.PENDING).select_related("team", "invited_by")
    q = request.GET.get("q", "").strip()
    explore = Team.objects.listed().exclude(memberships__player=request.user).annotate(members=Count("memberships", distinct=True))
    if q:
        explore = explore.filter(Q(name__icontains=q) | Q(city__icontains=q))
    elif getattr(request.user, "profile", None) and request.user.profile.city:
        same_city = Case(When(city=request.user.profile.city, then=Value(0)), default=Value(1))
        explore = explore.order_by(same_city, "name")
    return render(request, "teams/mine.html", {"section": "teams", "teams": teams, "invites": invites, "explore": explore[:12], "q": q})


def discover(request):
    qs = Team.objects.listed().annotate(members=Count("memberships", distinct=True)).select_related("captain")
    filters = {k: request.GET.get(k, "").strip() for k in ("q", "city", "sport", "position", "open")}
    if filters["q"]:
        qs = qs.filter(Q(name__icontains=filters["q"]) | Q(description__icontains=filters["q"]))
    if filters["city"]:
        qs = qs.filter(city=filters["city"])
    if filters["sport"] in Sport.values:
        qs = qs.filter(sport=filters["sport"])
    if filters["open"] == "1":
        qs = qs.filter(is_open=True)
    teams = list(qs.order_by("name"))
    if filters["position"] in Profile.Position.values:  # a JSON list, filtered in Python so it works on every database
        teams = [t for t in teams if filters["position"] in (t.wanted_positions or [])]
    page = Paginator(teams, 24).get_page(request.GET.get("page"))
    query = urlencode({k: v for k, v in filters.items() if v})
    return render(request, "teams/discover.html", {
        "section": "teams", "page": page, "filters": filters, "query": query, "cities": SAUDI_CITIES, "sports": Sport.choices,
        "positions": Profile.Position.choices,
    })


@not_for_owners_or_scouts
@not_for_organizers
@login_required
def invitations(request):
    pending = (Invite.objects.filter(invited=request.user, status=Invite.Status.PENDING)
               .select_related("team", "team__captain", "invited_by").annotate(members=Count("team__memberships")))
    history = (Invite.objects.filter(invited=request.user).exclude(status=Invite.Status.PENDING)
               .select_related("team", "invited_by")[:20])
    return render(request, "teams/invites.html", {"section": "teams", "pending": pending, "history": history})


@not_for_owners_or_scouts
@not_for_organizers
@login_required
def create(request):
    form = TeamForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            team = services.create_team(captain=request.user, team=form.save(commit=False))
        except services.TeamError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"أسست {team}! ادعُ ربعك.")
            return redirect("teams:dashboard", team.pk)
    return render(request, "teams/form.html", {"section": "teams", "form": form})


@login_required
def edit(request, pk):
    team = get_object_or_404(Team, pk=pk)
    if not team.is_captain(request.user):
        raise PermissionDenied("تعديل الفريق للقائد بس.")
    form = TeamForm(request.POST or None, request.FILES or None, instance=team)
    if request.method == "POST" and form.is_valid():
        try:
            services.update_team(form.save(commit=False), by=request.user, changed=form.changed_data)
        except services.TeamError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "انحفظت بيانات الفريق.")
            return redirect("teams:dashboard", team.pk)
    return render(request, "teams/form.html", {"section": "teams", "form": form, "team": team})


@login_required
@require_POST
def set_status(request, pk):
    team = get_object_or_404(Team, pk=pk)
    active = request.POST.get("active") == "1"
    try:
        services.set_active(team, by=request.user, active=active)
    except services.TeamError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "رجع الفريق نشط." if active else "وقّفت الفريق. ما يظهر في البحث وما يقدر يسجّل في بطولات.")
    return redirect("teams:dashboard", team.pk)


def _context(request, team):
    membership = team.membership_of(request.user)
    return {
        "section": "teams", "team": team, "membership": membership, "is_member": membership is not None,
        "is_captain": team.is_captain(request.user), "is_leader": bool(membership and membership.is_leader),
    }


def detail(request, pk):
    team = _visible(request, pk)
    context = _context(request, team)
    context.update({
        "members": team.memberships.select_related("player", "player__profile").order_by(ROLE_ORDER, "joined_at"),
        "matches": team.matches.select_related("stadium").order_by("-start")[:10],
        "fixtures": team_history(team)[:10],
        "entries": team.tournament_entries.filter(status=Entry.Status.APPROVED).select_related("tournament"),
        "record": team_record(team),
    })
    return render(request, "teams/detail.html", context)


@login_required
def dashboard(request, pk):
    team = get_object_or_404(Team.objects.select_related("captain"), pk=pk)
    context = _context(request, team)
    if not context["is_member"] and not request.user.is_staff:
        if not team.can_view(request.user):
            raise Http404
        messages.info(request, "لوحة الفريق لأعضائه. هذي صفحته العامة.")
        return redirect(team)
    now = timezone.now()
    context.update({
        "members": team.memberships.select_related("player", "player__profile").order_by(ROLE_ORDER, "joined_at"),
        "record": team_record(team),
        "upcoming_fixtures": upcoming_for_team(team)[:8],
        "upcoming_matches": team.matches.upcoming(now).select_related("stadium")[:8],
        "past_matches": team.matches.filter(end__lte=now).select_related("stadium").order_by("-start")[:8],
        "results": team_history(team)[:8],
        "entries": team.tournament_entries.select_related("tournament").order_by("-created_at"),
        "pending": (team.invites.filter(status=Invite.Status.PENDING).select_related("invited", "invited_by")
                    if context["is_leader"] else []),
        "invite_form": InviteForm() if context["is_leader"] and team.is_active else None,
    })
    return render(request, "teams/dashboard.html", context)


def members_view(request, pk):
    team = _visible(request, pk)
    context = _context(request, team)
    context["members"] = team.memberships.select_related("player", "player__profile").order_by(ROLE_ORDER, "joined_at")
    return render(request, "teams/members.html", context)


def _back(request, team):
    target = request.POST.get("next", "")
    if target in ("members", "dashboard"):
        return redirect(f"teams:{target}", team.pk)
    return redirect(team)


def _do(request, team, func, success):
    try:
        func()
    except services.TeamError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success)
    return _back(request, team)


@login_required
@require_POST
def invite(request, pk):
    team = get_object_or_404(Team, pk=pk)
    form = InviteForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["who"][0])
        return _back(request, team)
    player = form.cleaned_data["who"]
    return _do(request, team, lambda: services.invite(team, by=request.user, player=player), f"وصلت الدعوة لـ{player}.")


@login_required
@require_POST
def cancel_invite(request, invite_pk):
    item = get_object_or_404(Invite.objects.select_related("team"), pk=invite_pk)
    return _do(request, item.team, lambda: services.cancel_invite(item, by=request.user), "انلغت الدعوة.")


@not_for_owners_or_scouts
@login_required
@require_POST
def answer(request, invite_pk):
    item = get_object_or_404(Invite.objects.select_related("team"), pk=invite_pk, invited=request.user)
    accept = request.POST.get("accept") == "1"
    try:
        services.answer_invite(item, by=request.user, accept=accept)
    except services.TeamError as error:
        messages.error(request, str(error))
        return redirect("teams:invites")
    messages.success(request, f"صرت عضو في {item.team}!" if accept else "رفضت الدعوة.")
    if accept:
        return redirect("teams:dashboard", item.team.pk)
    return redirect("teams:invites" if request.POST.get("next") == "invites" else "teams:mine")


@not_for_owners_or_scouts
@login_required
@require_POST
def join(request, pk):
    team = get_object_or_404(Team, pk=pk)
    return _do(request, team, lambda: services.join_open_team(team, request.user), f"صرت عضو في {team}!")


@login_required
@require_POST
def leave(request, pk):
    team = get_object_or_404(Team, pk=pk)
    try:
        services.leave_team(team, request.user)
    except services.TeamError as error:
        messages.error(request, str(error))
        return redirect(team)
    messages.success(request, f"طلعت من {team}.")
    return redirect("teams:mine")


@login_required
@require_POST
def member_action(request, pk, user_pk):
    team = get_object_or_404(Team, pk=pk)
    player = get_object_or_404(User, pk=user_pk)
    action = request.POST.get("action")
    if action == "captain":
        return _do(request, team, lambda: services.make_captain(team, by=request.user, player=player), f"{player} صار القائد.")
    if action in ("vice", "player"):
        label = "نائب القائد" if action == "vice" else "لاعب"
        return _do(request, team, lambda: services.set_role(team, by=request.user, player=player, role=action), f"{player} صار {label}.")
    if action == "remove":
        return _do(request, team, lambda: services.remove_member(team, by=request.user, player=player), f"شلت {player} من الفريق.")
    raise PermissionDenied


@login_required
def balance_view(request, pk):
    team = get_object_or_404(Team, pk=pk)
    if not team.is_member(request.user):
        messages.info(request, "الموزّع لأعضاء الفريق.")
        return redirect(team)
    members = {m.player_id: m.player for m in team.memberships.select_related("player", "player__profile")}
    chosen = [int(x) for x in request.GET.getlist("p") if x.isdigit() and int(x) in members]
    priority = request.GET.get("priority", "level")
    result = None
    if len(chosen) >= 4:
        side_a, side_b, gap = balance(players_from_users([members[i] for i in chosen]), priority)
        result = {"sides": [side_a, side_b], "gap": gap}
    elif "p" in request.GET:
        messages.error(request, "اختر ٤ لاعبين على الأقل.")
    return render(request, "teams/balance.html", {
        "section": "teams", "team": team, "members": members.values(), "chosen": set(chosen), "priority": priority, "result": result,
    })
