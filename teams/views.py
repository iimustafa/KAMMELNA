from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Case, Count, Q, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from accounts.models import User, normalize_phone
from tournaments.services import team_history

from . import services
from .balancer import balance, players_from_users
from .models import Invite, Team
from .names import NAME_IDEAS


class NameInput(forms.TextInput):
    def render(self, name, value, attrs=None, renderer=None):
        attrs = {**(attrs or {}), "list": "team-name-ideas", "autocomplete": "off"}
        options = "".join(format_html('<option value="{}">', idea) for idea in NAME_IDEAS)
        return mark_safe(super().render(name, value, attrs, renderer) + f'<datalist id="team-name-ideas">{options}</datalist>')


class TeamForm(forms.ModelForm):
    class Meta:
        model = Team
        fields = ("name", "city", "description", "logo", "is_open")
        widgets = {
            "name": NameInput(attrs={"placeholder": "مثلاً: اتحاد الحي"}),
            "logo": forms.FileInput(attrs={"accept": "image/*"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["city"].choices = [("", "اختر المدينة")] + [c for c in self.fields["city"].choices if c[0]]
        self.fields["name"].help_text = "محتار؟ اضغط على الخانة وتطلع لك أفكار، وبدّل كلمة \"الحي\" باسم حيّك."


class InviteForm(forms.Form):
    who = forms.CharField(label="رقم جوال اللاعب أو اسم المستخدم", max_length=40,
                          widget=forms.TextInput(attrs={"dir": "ltr", "placeholder": "05XXXXXXXX أو username"}))

    def clean_who(self):
        value = self.cleaned_data["who"].strip()
        phone = normalize_phone(value)
        user = User.objects.filter(Q(phone=phone) | Q(username__iexact=value.lstrip("@"))).first()
        if user is None:
            raise forms.ValidationError("ما لقينا لاعب بهالرقم أو الاسم. تأكد إنه مسجّل في كملنا.")
        return user


@login_required
def my_teams(request):
    teams = Team.objects.filter(memberships__player=request.user).annotate(members=Count("memberships", distinct=True)).select_related("captain")
    invites = Invite.objects.filter(invited=request.user, status=Invite.Status.PENDING).select_related("team", "invited_by")
    q = request.GET.get("q", "").strip()
    explore = Team.objects.exclude(memberships__player=request.user).annotate(members=Count("memberships", distinct=True))
    if q:
        explore = explore.filter(Q(name__icontains=q) | Q(city__icontains=q))
    elif getattr(request.user, "profile", None) and request.user.profile.city:
        same_city = Case(When(city=request.user.profile.city, then=Value(0)), default=Value(1))
        explore = explore.order_by(same_city, "name")
    return render(request, "teams/mine.html", {"section": "teams", "teams": teams, "invites": invites, "explore": explore[:12], "q": q})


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
            return redirect(team)
    return render(request, "teams/form.html", {"section": "teams", "form": form})


@login_required
def edit(request, pk):
    team = get_object_or_404(Team, pk=pk, captain=request.user)
    form = TeamForm(request.POST or None, request.FILES or None, instance=team)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "انحفظت بيانات الفريق.")
        return redirect(team)
    return render(request, "teams/form.html", {"section": "teams", "form": form, "team": team})


def detail(request, pk):
    team = get_object_or_404(Team.objects.select_related("captain"), pk=pk)
    members = team.memberships.select_related("player", "player__profile")
    user = request.user
    is_captain = team.is_captain(user)
    context = {
        "section": "teams", "team": team, "members": members, "is_member": team.is_member(user), "is_captain": is_captain,
        "matches": team.matches.select_related("stadium").order_by("-start")[:10],
        "fixtures": team_history(team)[:10],
        "entries": team.tournament_entries.select_related("tournament"),
    }
    if is_captain:
        context["invite_form"] = InviteForm()
        context["pending"] = team.invites.filter(status=Invite.Status.PENDING).select_related("invited")
    return render(request, "teams/detail.html", context)


def _do(request, team, func, success):
    try:
        func()
    except services.TeamError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success)
    return redirect(team)


@login_required
@require_POST
def invite(request, pk):
    team = get_object_or_404(Team, pk=pk)
    form = InviteForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["who"][0])
        return redirect(team)
    player = form.cleaned_data["who"]
    return _do(request, team, lambda: services.invite(team, by=request.user, player=player), f"وصلت الدعوة لـ{player}.")


@login_required
@require_POST
def answer(request, invite_pk):
    item = get_object_or_404(Invite.objects.select_related("team"), pk=invite_pk, invited=request.user)
    accept = request.POST.get("accept") == "1"
    try:
        services.answer_invite(item, by=request.user, accept=accept)
    except services.TeamError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"صرت عضو في {item.team}!" if accept else "رفضت الدعوة.")
    return redirect(item.team if accept else request.POST.get("next") or "teams:mine")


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
    if request.POST.get("action") == "captain":
        return _do(request, team, lambda: services.make_captain(team, by=request.user, player=player), f"{player} صار القائد.")
    return _do(request, team, lambda: services.remove_member(team, by=request.user, player=player), f"شلت {player} من الفريق.")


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
