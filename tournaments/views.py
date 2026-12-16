from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from accounts.models import SAUDI_CITIES
from stadiums.models import Stadium
from teams.models import Team

from accounts.models import User

from . import services
from .models import Fixture, FixtureEvent, Tournament
from .rules import DEFAULT_RULES, parse_rules
from .stats import tournament_stats


class TournamentForm(forms.ModelForm):
    class Meta:
        model = Tournament
        fields = ("name", "city", "stadium", "size", "starts_on", "registration_closes", "max_teams", "min_players",
                  "entry_fee", "prize", "description", "rules")
        widgets = {
            "starts_on": forms.DateInput(attrs={"type": "date"}),
            "registration_closes": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "rules": forms.Textarea(attrs={"rows": 16}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stadium"].queryset = Stadium.objects.public().order_by("city", "name")
        self.fields["stadium"].required = False
        self.fields["stadium"].empty_label = "يتحدد لاحقًا"
        if not self.instance.pk:
            self.fields["rules"].initial = DEFAULT_RULES
        self.fields["rules"].help_text = "كتبنا لك شروط جاهزة، عدّل عليها براحتك. العنوان ينتهي بـ : وكل شرط في سطر يبدأ بـ -"
        self.fields["city"].choices = [("", "اختر المدينة")] + [c for c in self.fields["city"].choices if c[0]]

    def clean(self):
        data = super().clean()
        starts, closes = data.get("starts_on"), data.get("registration_closes")
        today = timezone.localdate()
        if starts and starts < today:
            self.add_error("starts_on", "اختر تاريخ جاي.")
        if starts and closes and closes > starts:
            self.add_error("registration_closes", "التسجيل لازم يقفل قبل بداية البطولة أو بنفس اليوم.")
        return data


def tournament_list(request):
    show = request.GET.get("show", "open")
    city = request.GET.get("city", "")
    qs = Tournament.objects.exclude(status=Tournament.Status.DRAFT).annotate(teams=Count("entries")).select_related("stadium")
    tabs = {
        "open": qs.filter(status=Tournament.Status.OPEN),
        "ongoing": qs.filter(status=Tournament.Status.ONGOING),
        "finished": qs.filter(status=Tournament.Status.FINISHED).select_related("champion__team"),
    }
    if show not in tabs:
        show = "open"
    items = tabs[show]
    if city:
        items = items.filter(city=city)
    mine = None
    if request.user.is_authenticated and services.can_organize(request.user):
        mine = Tournament.objects.filter(organizer=request.user).annotate(teams=Count("entries")).order_by("-created_at")
    return render(request, "tournaments/list.html", {
        "section": "tournaments", "items": items.order_by("starts_on" if show != "finished" else "-starts_on"),
        "show": show, "city": city, "cities": SAUDI_CITIES, "counts": {k: v.count() for k, v in tabs.items()}, "mine": mine,
    })


def detail(request, pk):
    tournament = get_object_or_404(Tournament.objects.select_related("stadium", "organizer", "champion__team"), pk=pk)
    user = request.user
    is_organizer = user.is_authenticated and (user.pk == tournament.organizer_id or user.is_staff)
    if not tournament.is_public and not is_organizer:
        raise PermissionDenied("البطولة لسا ما انفتحت.")
    entries = tournament.entries.select_related("team").annotate(members=Count("team__memberships"))
    my_teams = Team.objects.filter(captain=user).annotate(members=Count("memberships")) if user.is_authenticated else Team.objects.none()
    entered = set(entries.values_list("team_id", flat=True))
    return render(request, "tournaments/detail.html", {
        "section": "tournaments", "t": tournament, "entries": entries, "is_organizer": is_organizer,
        "bracket": services.bracket(tournament) if tournament.bracket_size else [],
        "my_teams": [team for team in my_teams if team.pk not in entered],
        "my_entered": [team for team in my_teams if team.pk in entered],
        "can_register": tournament.registration_open() and tournament.spots_left > 0,
        "upcoming": tournament.fixtures.filter(winner__isnull=True, home__isnull=False, away__isnull=False).select_related("tournament", "home__team", "away__team").order_by("scheduled_at", "round", "slot"),
        "stats": tournament_stats(tournament) if tournament.bracket_size else None,
        "rules": parse_rules(tournament.rules),
        "results": tournament.fixtures.filter(winner__isnull=False, is_bye=False).select_related("tournament", "home__team", "away__team").order_by("-round", "slot"),
    })


@login_required
def create(request):
    if not services.can_organize(request.user):
        raise PermissionDenied("إنشاء البطولات لحسابات المنظمين.")
    form = TournamentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        tournament = form.save(commit=False)
        tournament.organizer = request.user
        tournament.save()
        messages.success(request, "انحفظت البطولة كمسودة. افتح التسجيل لما تكون جاهز.")
        return redirect(tournament)
    return render(request, "tournaments/form.html", {"section": "tournaments", "form": form})


@login_required
def edit(request, pk):
    tournament = get_object_or_404(Tournament, pk=pk)
    if request.user.pk != tournament.organizer_id and not request.user.is_staff:
        raise PermissionDenied
    if tournament.status in (Tournament.Status.ONGOING, Tournament.Status.FINISHED):
        messages.error(request, "ما تقدر تعدّل بطولة بدأت.")
        return redirect(tournament)
    form = TournamentForm(request.POST or None, instance=tournament)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "انحفظت التعديلات.")
        return redirect(tournament)
    return render(request, "tournaments/form.html", {"section": "tournaments", "form": form, "t": tournament})


def _run(request, tournament, func, success):
    try:
        func()
    except services.TournamentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success)
    return redirect(tournament)


@login_required
@require_POST
def action(request, pk, what):
    tournament = get_object_or_404(Tournament, pk=pk)
    user = request.user
    if what == "open":
        return _run(request, tournament, lambda: services.open_registration(tournament, by=user), "انفتح التسجيل! الفرق تقدر تسجّل الحين.")
    if what == "start":
        return _run(request, tournament, lambda: services.start(tournament, by=user), "انطلقت البطولة ونزل جدول خروج المغلوب.")
    team = get_object_or_404(Team, pk=request.POST.get("team") or 0)
    if what == "register":
        return _run(request, tournament, lambda: services.register(tournament, team, by=user), f"تسجّل {team} في البطولة!")
    if what == "withdraw":
        return _run(request, tournament, lambda: services.withdraw(tournament, team, by=user), f"انسحب {team} من البطولة.")
    raise PermissionDenied


@login_required
@require_POST
def result(request, pk, fixture_pk):
    fixture = get_object_or_404(Fixture.objects.select_related("tournament", "home__team", "away__team"), pk=fixture_pk, tournament_id=pk)
    tournament = fixture.tournament
    if "schedule" in request.POST:
        when = parse_datetime(request.POST.get("scheduled_at") or "")
        if when is None:
            messages.error(request, "اختر موعد صحيح.")
            return redirect(tournament)
        if timezone.is_naive(when):
            when = timezone.make_aware(when)
        return _run(request, tournament, lambda: services.schedule(fixture, by=request.user, when=when), "انحفظ موعد المباراة.")
    try:
        home, away = int(request.POST.get("home_score", "")), int(request.POST.get("away_score", ""))
    except ValueError:
        messages.error(request, "اكتب نتيجة الفريقين بالأرقام.")
        return redirect(tournament)
    return _run(request, tournament, lambda: services.record_result(
        fixture, by=request.user, home_score=home, away_score=away, penalties_winner=request.POST.get("penalties") or None,
    ), "انحفظت النتيجة وتأهل الفائز.")


def fixture_page(request, pk, fixture_pk):
    fixture = get_object_or_404(
        Fixture.objects.select_related("tournament", "home__team", "away__team", "winner"), pk=fixture_pk, tournament_id=pk,
    )
    tournament = fixture.tournament
    if not fixture.is_played:
        messages.info(request, "تفاصيل المباراة تطلع بعد ما تنسجّل نتيجتها.")
        return redirect(tournament)
    user = request.user
    is_organizer = user.is_authenticated and (user.pk == tournament.organizer_id or user.is_staff)
    sides = [
        {"entry": entry, "players": [m.player for m in entry.team.memberships.select_related("player").order_by("player__first_name")]}
        for entry in (fixture.home, fixture.away)
    ]
    return render(request, "tournaments/fixture.html", {
        "section": "tournaments", "t": tournament, "f": fixture, "is_organizer": is_organizer, "sides": sides,
        "events": fixture.events.select_related("player", "assist", "entry__team"), "kinds": FixtureEvent.Kind.choices,
    })


@login_required
@require_POST
def add_event(request, pk, fixture_pk):
    fixture = get_object_or_404(Fixture.objects.select_related("tournament", "home__team", "away__team"), pk=fixture_pk, tournament_id=pk)
    entry = fixture.home if request.POST.get("side") == "home" else fixture.away
    player = User.objects.filter(pk=request.POST.get("player") or 0).first()
    assist = User.objects.filter(pk=request.POST.get("assist") or 0).first()
    minute = request.POST.get("minute") or ""
    kind = request.POST.get("kind")
    back = redirect("tournaments:fixture", pk, fixture_pk)
    if player is None or kind not in FixtureEvent.Kind.values:
        messages.error(request, "اختر اللاعب ونوع الحدث.")
        return back
    if minute and not (minute.isdigit() and 1 <= int(minute) <= 130):
        messages.error(request, "الدقيقة لازم تكون رقم من ١ إلى ١٣٠.")
        return back
    try:
        services.add_event(fixture, by=request.user, entry=entry, kind=kind, player=player, assist=assist, minute=int(minute) if minute else None)
    except services.TournamentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "انضاف الحدث.")
    return back


@login_required
@require_POST
def remove_event(request, pk, fixture_pk, event_pk):
    event = get_object_or_404(FixtureEvent.objects.select_related("fixture__tournament"), pk=event_pk, fixture_id=fixture_pk, fixture__tournament_id=pk)
    try:
        services.remove_event(event, by=request.user)
    except services.TournamentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "انحذف الحدث.")
    return redirect("tournaments:fixture", pk, fixture_pk)
