from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from accounts.models import SAUDI_CITIES
from matches.models import Match
from stadiums.models import Stadium
from teams.models import Team

from . import crew as crew_service
from . import services, stats
from .forms import CancelForm, TournamentForm
from .models import Entry, Fixture, FixtureEvent, Tournament
from .rules import parse_rules

__all__ = ["TournamentForm"]  # kept importable from here
Status = Tournament.Status


def _get(request, pk, *related):
    tournament = get_object_or_404(Tournament.objects.select_related("stadium", "organizer", "champion__team", *related), pk=pk)
    if not tournament.is_public and not tournament.is_managed_by(request.user):
        raise PermissionDenied("البطولة لسا ما انفتحت.")
    return tournament


def _organizer_only(request, tournament):
    if not tournament.is_managed_by(request.user):
        raise PermissionDenied("هالصفحة لمنظم البطولة.")


def _base(request, tournament, tab):
    return {"section": "tournaments", "t": tournament, "tab": tab, "is_organizer": tournament.is_managed_by(request.user)}


def _run(request, target, func, success):
    try:
        func()
    except services.TournamentError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success)
    return redirect(target)


# ---- listing and editing ----

def tournament_list(request):
    show = request.GET.get("show", "open")
    city = request.GET.get("city", "")
    qs = (Tournament.objects.exclude(status=Status.DRAFT).select_related("stadium")
          .annotate(teams=Count("entries", filter=Q(entries__status=Entry.Status.APPROVED))))
    tabs = {
        "open": qs.filter(status__in=[Status.OPEN, Status.CLOSED]),
        "ongoing": qs.filter(status__in=[Status.UPCOMING, Status.ONGOING]),
        "finished": qs.filter(status__in=[Status.FINISHED, Status.CANCELLED]).select_related("champion__team"),
    }
    if show not in tabs:
        show = "open"
    items = tabs[show]
    if city:
        items = items.filter(city=city)
    mine = None
    if request.user.is_authenticated and services.can_organize(request.user):
        mine = (Tournament.objects.filter(organizer=request.user).order_by("-created_at")
                .annotate(teams=Count("entries", filter=Q(entries__status=Entry.Status.APPROVED)),
                          waiting=Count("entries", filter=Q(entries__status=Entry.Status.PENDING))))
    return render(request, "tournaments/list.html", {
        "section": "tournaments", "items": items.order_by("starts_on" if show != "finished" else "-starts_on"),
        "show": show, "city": city, "cities": SAUDI_CITIES, "counts": {k: v.count() for k, v in tabs.items()}, "mine": mine,
    })


@login_required
def create(request):
    if not services.can_organize(request.user):
        raise PermissionDenied("إنشاء البطولات لحسابات المنظمين.")
    form = TournamentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        tournament = form.save(commit=False)
        tournament.organizer = request.user
        tournament.save()
        services.log(tournament, "created", request.user, tournament.name)
        messages.success(request, "انحفظت البطولة كمسودة. افتح التسجيل لما تكون جاهز.")
        return redirect("tournaments:manage", tournament.pk)
    return render(request, "tournaments/form.html", {"section": "tournament_new", "form": form})


@login_required
def edit(request, pk):
    tournament = get_object_or_404(Tournament, pk=pk)
    _organizer_only(request, tournament)
    if tournament.fixtures.exists() or tournament.is_over:
        messages.error(request, "ما تقدر تعدّل بطولة نزلت قرعتها أو انتهت.")
        return redirect(tournament)
    form = TournamentForm(request.POST or None, request.FILES or None, instance=tournament)
    if request.method == "POST" and form.is_valid():
        form.save()
        services.log(tournament, "edited", request.user, "، ".join(form.changed_data))
        moved = {"starts_on": "تاريخ البداية", "ends_on": "تاريخ النهاية", "city": "المدينة"}
        changed = [label for field, label in moved.items() if field in form.changed_data]
        if changed:
            from market.services import event_changed

            event_changed(tournament=tournament, note="تغيّر: " + "، ".join(changed))
        messages.success(request, "انحفظت التعديلات.")
        return redirect("tournaments:manage", tournament.pk)
    return render(request, "tournaments/form.html", {"section": "tournaments", "form": form, "t": tournament})


# ---- public pages ----

def _my_teams(request, tournament):
    """The teams the user captains, split into already entered (with the entry) and not."""
    if not request.user.is_authenticated:
        return [], []
    teams = list(Team.objects.filter(captain=request.user).annotate(members=Count("memberships")))
    entries = {e.team_id: e for e in tournament.entries.filter(team__in=teams, status__in=Entry.ACTIVE)}
    entered = [(team, entries[team.pk]) for team in teams if team.pk in entries]
    free = [team for team in teams if team.pk not in entries]
    return free, entered


def detail(request, pk):
    tournament = _get(request, pk)
    free, entered = _my_teams(request, tournament)
    fixtures = tournament.fixtures.select_related("tournament", "home__team", "away__team", "winner")
    players = stats.player_table(tournament) if tournament.bracket_size else []
    context = _base(request, tournament, "overview")
    context.update({
        "entries": tournament.approved_entries().select_related("team").annotate(members=Count("team__memberships")),
        "pending_count": tournament.entries.filter(status=Entry.Status.PENDING).count(),
        "bracket": services.bracket(tournament) if tournament.bracket_size else [],
        "my_teams": free, "my_entered": entered,
        "can_register": tournament.registration_open() and tournament.spots_left > 0,
        "upcoming": fixtures.filter(home__isnull=False, away__isnull=False).exclude(status=Fixture.Status.COMPLETED).order_by("scheduled_at", "round", "slot")[:6],
        "results": fixtures.filter(status=Fixture.Status.COMPLETED, is_bye=False).order_by("-confirmed_at", "-round")[:6],
        "rules": parse_rules(tournament.rules),
        "current_round": tournament.round_name(tournament.current_round) if tournament.bracket_size and tournament.current_round else None,
        "totals": stats.totals(tournament) if tournament.bracket_size else None,
        "boards": stats.leaderboards(tournament, players, limit=3) if players else None,
        "crew": crew_service.crew(tournament),
    })
    return render(request, "tournaments/detail.html", context)


def register_page(request, pk):
    tournament = _get(request, pk)
    free, entered = _my_teams(request, tournament)
    options = [(team, services.check_team_eligible(tournament, team)) for team in free]
    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        team = get_object_or_404(Team, pk=request.POST.get("team") or 0, captain=request.user)
        try:
            entry = services.register(tournament, team, by=request.user)
        except services.TournamentError as error:
            messages.error(request, str(error))
            return redirect("tournaments:register", tournament.pk)
        messages.success(request, f"وصل طلب {team}، ينتظر موافقة المنظم." if entry.status == Entry.Status.PENDING else f"تسجّل {team} في البطولة!")
        return redirect(tournament)
    context = _base(request, tournament, "register")
    context.update({
        "options": options, "my_entered": entered, "can_register": tournament.registration_open() and tournament.spots_left > 0,
        "history": (tournament.entries.filter(team__captain=request.user).exclude(status__in=Entry.ACTIVE).select_related("team")
                    if request.user.is_authenticated else []),
    })
    return render(request, "tournaments/register.html", context)


def bracket_page(request, pk):
    tournament = _get(request, pk)
    context = _base(request, tournament, "bracket")
    context["bracket"] = services.bracket(tournament) if tournament.bracket_size else []
    if context["is_organizer"] and not tournament.bracket_size and tournament.status in (Status.OPEN, Status.CLOSED):
        seed = request.GET.get("seed")
        try:
            context["preview"] = services.preview(tournament, by=request.user, seed=int(seed) if seed and seed.isdigit() else None)
        except services.TournamentError as error:
            context["preview_error"] = str(error)
    return render(request, "tournaments/bracket.html", context)


def fixtures_page(request, pk):
    tournament = _get(request, pk)
    fixtures = list(tournament.fixtures.select_related("tournament", "home__team", "away__team", "winner", "stadium"))
    context = _base(request, tournament, "fixtures")
    context["rounds"] = [{"name": tournament.round_name(n), "fixtures": [f for f in fixtures if f.round == n and not f.is_bye]}
                         for n in range(1, tournament.rounds + 1)] if tournament.bracket_size else []
    context["byes"] = [f for f in fixtures if f.is_bye]
    return render(request, "tournaments/fixtures.html", context)


def results_page(request, pk):
    tournament = _get(request, pk)
    context = _base(request, tournament, "results")
    context["results"] = (tournament.fixtures.filter(status=Fixture.Status.COMPLETED, is_bye=False)
                          .select_related("tournament", "home__team", "away__team", "winner", "mvp").prefetch_related("events__player")
                          .order_by("-round", "slot"))
    return render(request, "tournaments/results.html", context)


def stats_page(request, pk):
    tournament = _get(request, pk)
    players = stats.player_table(tournament)
    context = _base(request, tournament, "stats")
    context.update({
        "teams": stats.team_table(tournament), "boards": stats.leaderboards(tournament, players),
        "players": sorted(players, key=lambda p: (-p["goals"], -p["assists"], p["name"])),
        "totals": stats.totals(tournament), "min_ratings": stats.MIN_RATINGS,
    })
    return render(request, "tournaments/stats.html", context)


def fixture_page(request, pk, fixture_pk):
    tournament = _get(request, pk)
    fixture = get_object_or_404(Fixture.objects.select_related("tournament", "home__team", "away__team", "winner", "stadium", "match", "mvp"),
                                pk=fixture_pk, tournament=tournament)
    context = _base(request, tournament, "fixtures")
    context.update({"f": fixture, "events": fixture.events.select_related("player", "assist")})
    if fixture.home_id and fixture.away_id:
        squads = {side: list(getattr(fixture, side).team.memberships.select_related("player").order_by("player__first_name"))
                  for side in ("home", "away")}
        played = set(fixture.appearances.values_list("player_id", flat=True))
        context.update({"squads": squads, "played": played,
                        "lineup": {side: [m.player for m in squads[side] if m.player_id in played] for side in squads}})
        if context["is_organizer"] and not fixture.is_confirmed:
            context["kinds"] = FixtureEvent.Kind.choices
            context["options"] = [(getattr(fixture, side).team.name, [(f"{side}:{m.player_id}", m.player.get_full_name() or m.player.username)
                                                                    for m in squads[side]]) for side in ("home", "away")]
            rows = [{"kind": e.kind, "player": f"{e.side}:{e.player_id}", "assist": f"{e.side}:{e.assist_id}" if e.assist_id else "",
                     "minute": e.minute} for e in context["events"]]
            rows += [{"kind": "", "player": "", "assist": "", "minute": None} for _ in range(max(4, 8 - len(rows)))]
            for n, row in enumerate(rows):
                row.update(n=n, key=str(n))
            context["rows"] = rows
            mvp_side = fixture.side_of(fixture.appearances.filter(player_id=fixture.mvp_id).values_list("entry_id", flat=True).first())
            context["mvp_value"] = f"{mvp_side}:{fixture.mvp_id}" if fixture.mvp_id and mvp_side else ""
            context["stadiums"] = Stadium.objects.public().order_by("city", "name")
            captains = [fixture.home.team.captain_id, fixture.away.team.captain_id, tournament.organizer_id]
            window = timezone.now() - timedelta(days=60)
            context["matches"] = (Match.objects.filter(organizer_id__in=captains, start__gte=window)
                                  .filter(Q(tournament_fixture__isnull=True) | Q(tournament_fixture=fixture))
                                  .filter(Q(team__isnull=True) | Q(team_id__in=[fixture.home.team_id, fixture.away.team_id]))
                                  .select_related("stadium").order_by("start")[:30])
    return render(request, "tournaments/fixture.html", context)


# ---- organizer ----

@login_required
def manage(request, pk):
    tournament = _get(request, pk)
    _organizer_only(request, tournament)
    context = _base(request, tournament, "manage")
    entries = tournament.entries.select_related("team", "team__captain").annotate(members=Count("team__memberships"))
    context.update({
        "pending": [e for e in entries if e.status == Entry.Status.PENDING],
        "approved": [e for e in entries if e.status == Entry.Status.APPROVED],
        "past": [e for e in entries if e.status not in Entry.ACTIVE],
        "attention": tournament.fixtures.filter(home__isnull=False, away__isnull=False).exclude(status=Fixture.Status.COMPLETED)
                     .select_related("tournament", "home__team", "away__team").order_by("round", "slot"),
        "cancel_form": CancelForm(),
        "log": tournament.log.select_related("by")[:15],
        "can_draw": not tournament.bracket_size and tournament.status in (Status.OPEN, Status.CLOSED),
    })
    return render(request, "tournaments/manage.html", context)


@login_required
def crew_page(request, pk):
    """The organizer's crew room: who's confirmed, who hasn't answered, who to rate, and who to invite."""
    from decimal import Decimal, InvalidOperation

    from professionals.models import Kind, ProfessionalProfile, ProRequest

    tournament = _get(request, pk)
    if tournament.organizer_id != request.user.pk:
        raise PermissionDenied("طاقم البطولة يديره منظمها.")
    kind = request.GET.get("kind") if request.GET.get("kind") in Kind.values else Kind.REFEREE
    city = request.GET.get("city", "") if request.GET.get("city", "") in SAUDI_CITIES else ""
    query = request.GET.get("q", "").strip()[:60]
    if request.method == "POST":
        profile = get_object_or_404(ProfessionalProfile.objects.published(), pk=request.POST.get("profile") or 0)
        starts_at = parse_datetime(request.POST.get("starts_at", ""))
        if starts_at is not None and timezone.is_naive(starts_at):
            starts_at = timezone.make_aware(starts_at)
        price = request.POST.get("price", "").strip()
        try:
            price = Decimal(price) if price else None
        except InvalidOperation:
            price = None
        if starts_at is None:
            messages.error(request, "حدد الموعد.")
        else:
            try:
                crew_service.invite(tournament, by=request.user, profile=profile, service_type=request.POST.get("service", ""),
                                    starts_at=starts_at, note=request.POST.get("note", "")[:1000], agreed_price=price,
                                    contact=request.POST.get("contact", ""))
            except services.TournamentError as error:
                messages.error(request, str(error))
            else:
                messages.success(request, f"وصل طلبك لـ{profile.display_name}، أول ما يقبل ينضم لطاقم البطولة.")
        return redirect(f"{request.path}?kind={profile.kind}")
    context = _base(request, tournament, "crew")
    items = list(crew_service.requests_for(tournament))
    candidates = list(crew_service.candidates(tournament, kind, city=city, query=query)[:12])
    context.update({
        "kinds": Kind.choices, "kind": kind, "city": city, "q": query, "cities": SAUDI_CITIES,
        "confirmed": [i for i in items if i.status in (ProRequest.Status.ACCEPTED, ProRequest.Status.COMPLETED)],
        "waiting": [i for i in items if i.status == ProRequest.Status.PENDING],
        "closed": [i for i in items if i.status in (ProRequest.Status.DECLINED, ProRequest.Status.CANCELLED)],
        "candidates": candidates,
        "services": [(value, dict(ProRequest._meta.get_field("service_type").choices)[value]) for value in crew_service.SERVICES[kind]],
        "default_start": timezone.localtime(crew_service.default_start(tournament)).strftime("%Y-%m-%dT%H:%M"),
        "can_invite": tournament.status not in (Status.FINISHED, Status.CANCELLED), "now": timezone.now(),
    })
    return render(request, "tournaments/crew.html", context)


@login_required
@require_POST
def decide_entry(request, pk, entry_pk, decision):
    tournament = get_object_or_404(Tournament, pk=pk)
    entry = get_object_or_404(Entry.objects.select_related("team", "tournament"), pk=entry_pk, tournament=tournament)
    if decision not in ("approve", "reject"):
        raise PermissionDenied
    approve = decision == "approve"
    return _run(request, f"/tournaments/{pk}/manage/",
                lambda: services.decide(entry, by=request.user, approve=approve, note=request.POST.get("note", "")),
                f"انقبل {entry.team}." if approve else f"انرفض طلب {entry.team}.")


@login_required
@require_POST
def save_seeds(request, pk):
    tournament = get_object_or_404(Tournament, pk=pk)
    seeds = {}
    for key, value in request.POST.items():
        if key.startswith("seed-") and key[5:].isdigit():
            seeds[int(key[5:])] = int(value) if value.strip().isdigit() else None
    return _run(request, f"/tournaments/{pk}/manage/", lambda: services.set_seeds(tournament, by=request.user, seeds=seeds), "انحفظ التصنيف.")


@login_required
@require_POST
def draw(request, pk):
    tournament = get_object_or_404(Tournament, pk=pk)
    seed = request.POST.get("seed", "")
    if not seed.isdigit():
        messages.error(request, "اعرض القرعة أول.")
        return redirect("tournaments:bracket", pk)
    return _run(request, f"/tournaments/{pk}/bracket/",
                lambda: services.confirm_draw(tournament, by=request.user, seed=int(seed), signature=request.POST.get("signature") or ""),
                "اعتمدت القرعة ونزل جدول خروج المغلوب.")


@login_required
@require_POST
def reset(request, pk):
    tournament = get_object_or_404(Tournament, pk=pk)
    return _run(request, f"/tournaments/{pk}/manage/",
                lambda: services.reset_draw(tournament, by=request.user, confirm_name=request.POST.get("confirm_name", "")),
                "انعادت القرعة. النتائج القديمة محفوظة في سجل البطولة.")


@login_required
@require_POST
def action(request, pk, what):
    tournament = get_object_or_404(Tournament, pk=pk)
    user = request.user
    manage_url = f"/tournaments/{pk}/manage/"
    if what == "open":
        return _run(request, manage_url, lambda: services.open_registration(tournament, by=user), "انفتح التسجيل! الفرق تقدر تسجّل الحين.")
    if what == "close":
        return _run(request, manage_url, lambda: services.close_registration(tournament, by=user), "قفلت التسجيل. اسحب القرعة لما تكون جاهز.")
    if what == "start":
        return _run(request, tournament, lambda: services.start(tournament, by=user), "انطلقت البطولة ونزل جدول خروج المغلوب.")
    if what == "cancel":
        form = CancelForm(request.POST)
        reason = form.cleaned_data["reason"] if form.is_valid() else ""
        return _run(request, tournament, lambda: services.cancel(tournament, by=user, reason=reason), "انلغت البطولة ووصل الخبر للفرق.")
    team = get_object_or_404(Team, pk=request.POST.get("team") or 0)
    if what == "register":
        return _run(request, tournament, lambda: services.register(tournament, team, by=user), f"وصل تسجيل {team}.")
    if what == "withdraw":
        return _run(request, tournament, lambda: services.withdraw(tournament, team, by=user), f"انسحب {team} من البطولة.")
    raise PermissionDenied


def _when(request):
    when = parse_datetime(request.POST.get("scheduled_at") or "")
    if when is not None and timezone.is_naive(when):
        when = timezone.make_aware(when)
    return when


def _pick(value):
    """'home:12' → ('home', 12)."""
    side, _, pk = (value or "").partition(":")
    if side in ("home", "away") and pk.isdigit():
        return side, int(pk)
    return None, None


def _result_payload(request):
    events = []
    count = int(request.POST.get("event_count") or 0)
    for i in range(min(count, 60)):
        kind = request.POST.get(f"event-{i}-kind", "")
        side, player = _pick(request.POST.get(f"event-{i}-player"))
        if not kind or not player:
            continue
        assist_side, assist = _pick(request.POST.get(f"event-{i}-assist"))
        if assist and assist_side != side:
            raise services.TournamentError("صانع الهدف لازم يكون من نفس فريق الهداف.")
        events.append({"kind": kind, "side": side, "player": player, "assist": assist, "minute": request.POST.get(f"event-{i}-minute") or None})
    lineup = {side: [int(x) for x in request.POST.getlist(f"{side}_players") if x.isdigit()] for side in ("home", "away")}
    _, mvp = _pick(request.POST.get("mvp"))
    return events, lineup, mvp


@login_required
@require_POST
def fixture_action(request, pk, fixture_pk, what):
    fixture = get_object_or_404(Fixture.objects.select_related("tournament", "home__team", "away__team"), pk=fixture_pk, tournament_id=pk)
    tournament = fixture.tournament
    if not tournament.is_managed_by(request.user):
        raise PermissionDenied("هالإجراء لمنظم البطولة.")
    back = fixture.get_absolute_url()
    user = request.user
    if what == "schedule":
        when = _when(request)
        if when is None:
            messages.error(request, "اختر موعد صحيح.")
            return redirect(back)
        stadium = Stadium.objects.public().filter(pk=request.POST.get("stadium") or 0).first()
        return _run(request, request.POST.get("next") == "fixtures" and f"/tournaments/{pk}/fixtures/" or back,
                    lambda: services.schedule(fixture, by=user, when=when, stadium=stadium), "انحفظ موعد المباراة.")
    if what == "status":
        return _run(request, back, lambda: services.set_fixture_status(fixture, by=user, status=request.POST.get("status"), note=request.POST.get("note", "")),
                    "تحدّثت حالة المباراة.")
    if what == "walkover":
        return _run(request, back, lambda: services.award_walkover(fixture, by=user, side=request.POST.get("side"), note=request.POST.get("note", "")),
                    "انعطى الفوز الإداري وتأهل الفريق.")
    if what == "confirm":
        return _run(request, back, lambda: services.confirm_result(fixture, by=user), "اعتمدت النتيجة وتأهل الفائز.")
    if what == "reopen":
        return _run(request, back, lambda: services.reopen_result(fixture, by=user), "انفتحت النتيجة للتعديل. اعتمدها من جديد بعد ما تصححها.")
    if what == "link":
        match = Match.objects.filter(pk=request.POST.get("match") or 0).first()
        return _run(request, back, lambda: services.link_match(fixture, by=user, match=match), "انحفظ ربط المباراة.")
    if what == "result":
        confirm = "confirm" in request.POST

        def save():
            events, lineup, mvp = _result_payload(request)
            services.save_result(fixture, by=user, home_score=request.POST.get("home_score"), away_score=request.POST.get("away_score"),
                                 home_penalties=request.POST.get("home_penalties") or None, away_penalties=request.POST.get("away_penalties") or None,
                                 events=events, lineup=lineup, mvp=mvp, note=request.POST.get("note", ""), confirm=confirm)
        return _run(request, back, save, "اعتمدت النتيجة وتأهل الفائز." if confirm else "انحفظت النتيجة كمسودة. اعتمدها لما تتأكد.")
    raise PermissionDenied


@login_required
@require_POST
def result(request, pk, fixture_pk):
    """Quick result from the overview or fixtures list: score (and penalties) saved and confirmed, or a schedule."""
    fixture = get_object_or_404(Fixture.objects.select_related("tournament", "home__team", "away__team"), pk=fixture_pk, tournament_id=pk)
    tournament = fixture.tournament
    if "schedule" in request.POST:
        when = _when(request)
        if when is None:
            messages.error(request, "اختر موعد صحيح.")
            return redirect(tournament)
        return _run(request, tournament, lambda: services.schedule(fixture, by=request.user, when=when), "انحفظ موعد المباراة.")
    return _run(request, tournament, lambda: services.record_result(
        fixture, by=request.user, home_score=request.POST.get("home_score"), away_score=request.POST.get("away_score"),
        home_penalties=request.POST.get("home_penalties") or None, away_penalties=request.POST.get("away_penalties") or None,
    ), "انحفظت النتيجة وتأهل الفائز.")
