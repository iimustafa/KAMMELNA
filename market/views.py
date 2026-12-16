from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Avg, Count, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from accounts.models import SAUDI_CITIES, User

from . import services
from .forms import QuoteForm, RequestForm, ReviewForm, ServiceForm
from .models import (
    CATEGORY_ICONS, FEATURE_TITLES, FEATURES, KIT_TYPES, PITCH_SIZES, SPORTS, UNITS_BY_CATEGORY, BlockedDay, Category, Service, ServiceImage, ServiceOption,
    ServiceRequest, ServiceReview,
)

S = ServiceRequest.Status
PAGE = 12
SORTS = [("relevance", "الأنسب"), ("rating", "الأعلى تقييمًا"), ("price", "الأرخص"), ("price_desc", "الأغلى"), ("new", "الأحدث")]

can_provide = services.can_provide  # kept importable from here


def _rated(qs):
    return qs.annotate(avg_rating=Avg("reviews__rating", filter=Q(reviews__is_hidden=False)),
                       reviews_count=Count("reviews", filter=Q(reviews__is_hidden=False), distinct=True))


# ---------------------------------------------------------------- discovery

def _filtered(g, category):
    """Discovery filters from the query string. Only published listings of active accounts are ever searched."""
    from professionals.models import BadgeAward, Qualification

    qs = _rated(Service.objects.active().select_related("provider", "pro_profile"))
    if category:
        qs = qs.filter(category=category)
    city = g.get("city", "")
    if city in SAUDI_CITIES:
        qs = qs.filter(Q(city=city) | Q(service_area__icontains=city))
    q = g.get("q", "").strip()[:80]
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q) | Q(provider__first_name__icontains=q)
                       | Q(provider__last_name__icontains=q) | Q(provider__username__icontains=q)
                       | Q(pro_profile__display_name__icontains=q))
    try:
        price_max = Decimal(g["price_max"]) if g.get("price_max") else None
    except InvalidOperation:
        price_max = None
    if price_max is not None:
        qs = qs.filter(price__isnull=False, price__lte=price_max)
    if g.get("rating") in ("3", "4"):
        qs = qs.filter(avg_rating__gte=int(g["rating"]))
    day = parse_date(g.get("date", "") or "")
    if day:
        busy = BlockedDay.objects.filter(day=day).values("provider_id")
        qs = qs.filter(Q(available_days="") | Q(available_days__contains=f",{day.weekday()},")).exclude(provider_id__in=busy)
    if g.get("specialty") and category in ("photographer", "commentator", "referee"):
        qs = qs.filter(pro_profile__specialties__slug=g["specialty"])
    if g.get("language") and category == "commentator":
        qs = qs.filter(pro_profile__languages__icontains=g["language"])
    if g.get("badge") and category in ("commentator", "referee"):
        qs = qs.filter(provider__badge_awards__badge__slug=g["badge"], provider__badge_awards__status=BadgeAward.Status.ACTIVE)
    if g.get("verified") and category == "referee":
        qs = qs.filter(pro_profile__qualifications__status=Qualification.Status.VERIFIED)
    if g.get("assessed") and category == "commentator":
        qs = qs.filter(provider__pro_recordings__is_published=True, provider__pro_recordings__assessment__status="completed")
    if g.get("kit") in dict(KIT_TYPES) and category == "kit_designer":
        qs = qs.filter(kit_types__contains=f",{g['kit']},")
    if category in FEATURES and g.get("feature") in dict(FEATURES[category]):
        qs = qs.filter(features__contains=f",{g['feature']},")
    if g.get("pitch") in dict(PITCH_SIZES) and category in ("photographer", "commentator", "referee"):
        qs = qs.filter(pitch_sizes__contains=f",{g['pitch']},")
    if g.get("sport") in dict(SPORTS):
        qs = qs.filter(sports__contains=f",{g['sport']},")
    return qs


def service_list(request):
    from professionals.models import BadgeDefinition, Specialty

    g = request.GET
    category = g.get("category", "") if g.get("category", "") in Category.values else ""
    sort = g.get("sort", "relevance") if g.get("sort") in dict(SORTS) else "relevance"
    order = {
        "relevance": [F("avg_rating").desc(nulls_last=True), "-reviews_count", "-updated_at"],
        "rating": [F("avg_rating").desc(nulls_last=True), "-reviews_count"],
        "price": [F("price").asc(nulls_last=True)],
        "price_desc": [F("price").desc(nulls_last=True)],
        "new": ["-created_at"],
    }[sort]
    qs = _filtered(g, category).distinct().order_by(*order, "pk")
    page = Paginator(qs, PAGE).get_page(g.get("page"))
    query = g.copy()
    query.pop("page", None)
    carry = {k: g[k] for k in ("design", "tournament", "match") if g.get(k, "").isdigit()}
    groups = {"photographer": ["photo"], "commentator": ["style"], "referee": ["role", "referee"]}.get(category, [])
    return render(request, "market/list.html", {
        "section": "market", "page": page, "query": query.urlencode(), "categories": Category.choices, "icons": CATEGORY_ICONS,
        "category": category, "city": g.get("city", ""), "cities": SAUDI_CITIES, "q": g.get("q", "").strip()[:80],
        "sort": sort, "sorts": SORTS, "price_max": g.get("price_max", ""), "rating": g.get("rating", ""), "date": g.get("date", ""),
        "specialty": g.get("specialty", ""), "specialties": Specialty.objects.filter(is_active=True, group__in=groups) if groups else [],
        "language": g.get("language", ""), "languages": ["العربية", "الإنجليزية"], "badge": g.get("badge", ""),
        "badges": BadgeDefinition.objects.filter(kind=category, is_active=True) if category in ("commentator", "referee") else [],
        "verified": g.get("verified", ""), "assessed": g.get("assessed", ""), "kit": g.get("kit", ""), "kits": KIT_TYPES,
        "sport": g.get("sport", ""), "sports": SPORTS, "is_provider": services.can_provide(request.user),
        "carry": urlencode(carry), "carry_items": carry.items(),
        "feature": g.get("feature", ""), "features": FEATURES.get(category, []), "feature_title": FEATURE_TITLES.get(category, ""),
        "pitch": g.get("pitch", ""), "pitches": PITCH_SIZES,
    })


def compare(request):
    ids = [int(x) for x in request.GET.getlist("ids") if x.isdigit()][:4]
    items = list(_rated(Service.objects.active().filter(pk__in=ids).select_related("provider", "pro_profile")))
    for item in items:
        item.done = services.completed_count(item.provider)
    return render(request, "market/compare.html", {"section": "market", "items": items})


def _crew_showcase(service):
    """Real samples from the linked crew profile: public photos, public voice samples, active badges, verified
    qualifications. Nothing is copied; everything is read from the professionals app."""
    from professionals import policy
    from professionals.models import BadgeAward, Qualification, Recording

    pro = service.pro_profile
    if pro is None or not policy.is_public(pro):
        return {}
    data = {"pro": pro}
    if pro.kind == "photographer":
        data["photos"] = list(pro.items.filter(is_public=True, is_archived=False, is_hidden_by_staff=False)
                              .filter(Q(album__isnull=True) | Q(album__is_public=True, album__is_archived=False))[:8])
    if pro.kind == "commentator":
        data["recordings"] = list(Recording.objects.filter(user=pro.user, is_published=True).select_related("test", "assessment")[:4])
        data["show_results"] = pro.show_assessments
    if pro.kind in ("commentator", "referee"):
        data["badges"] = BadgeAward.objects.filter(user=pro.user, badge__kind=pro.kind, status=BadgeAward.Status.ACTIVE,
                                                   is_public=True).select_related("badge")
    if pro.kind == "referee":
        data["qualifications"] = pro.qualifications.filter(status=Qualification.Status.VERIFIED)
    return data


def service_detail(request, pk):
    service = get_object_or_404(Service.objects.select_related("provider", "provider__profile", "pro_profile"), pk=pk)
    owner = request.user.pk == service.provider_id
    if not service.is_active and not owner:
        raise Http404("الخدمة مو معروضة.")
    form = None
    if request.user.is_authenticated and not owner and services.can_request(request.user):
        initial = {"needed_on": timezone.localdate()}
        for key in ("tournament", "match", "design"):
            if request.GET.get(key, "").isdigit():
                initial[key] = int(request.GET[key])
        form = RequestForm(request.POST or None, initial=initial, service=service, user=request.user)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            try:
                item = services.place_request(
                    service, by=request.user, needed_on=data["needed_on"], start_time=data.get("start_time"),
                    duration_minutes=data.get("duration_minutes"), location=data.get("location", ""), details=data["details"],
                    options=data.get("options") or [], match=data.get("match"), tournament=data.get("tournament"),
                    design=data.get("design"))
            except services.MarketError as error:
                form.add_error(None, str(error))
            else:
                messages.success(request, "وصل طلبك لمقدم الخدمة! تابعه من طلباتي.")
                return redirect(item)
    avg, count = services.rating_for(service=service)
    return render(request, "market/detail.html", {
        "section": "market", "service": service, "form": form, "is_owner": owner, "rating": avg, "reviews_count": count,
        "reviews": service.reviews.filter(is_hidden=False).select_related("reviewer")[:10],
        "options": service.options.filter(is_active=True), "images": service.images.all(),
        "done": services.completed_count(service.provider), **_crew_showcase(service),
    })


def provider_page(request, username):
    person = get_object_or_404(User.objects.select_related("profile"), username=username, is_active=True)
    listings = list(_rated(Service.objects.active().filter(provider=person)).order_by("category", "-created_at"))
    if not listings and request.user != person:
        raise Http404
    avg, count = services.rating_for(provider=person)
    return render(request, "market/provider.html", {
        "section": "market", "person": person, "listings": listings, "rating": avg, "reviews_count": count,
        "reviews": ServiceReview.objects.filter(provider=person, is_hidden=False).select_related("reviewer", "service")[:12],
        "done": services.completed_count(person),
        "crew": [p for p in person.pro_profiles.all() if p.is_published],
    })


# ---------------------------------------------------------------- customer

@login_required
def my_requests(request):
    show = "history" if request.GET.get("show") == "history" else "open"
    sent = ServiceRequest.objects.filter(requester=request.user).select_related("service", "service__provider")
    sent = sent.filter(status__in=ServiceRequest.OPEN) if show == "open" else sent.exclude(status__in=ServiceRequest.OPEN)
    return render(request, "market/requests.html", {
        "section": "market_requests", "sent": sent, "show": show,
        "waiting_me": ServiceRequest.objects.filter(requester=request.user, status__in=(S.QUOTED, S.ACCEPTED)).count(),
        "is_provider": services.can_provide(request.user),
    })


@login_required
def request_detail(request, pk):
    item = get_object_or_404(ServiceRequest.objects.select_related("service", "service__provider", "requester", "match",
                                                                   "tournament", "design"), pk=pk)
    if not item.can_view(request.user):
        raise PermissionDenied("هالطلب مو لك.")
    who = services.side(request.user, item)
    review = getattr(item, "review", None)
    design_rows = design_colors = None
    if item.design_snapshot:
        from kits import schema

        try:
            design_rows, design_colors = schema.summary(schema.clean(item.design_snapshot.get("config", {})))
        except schema.DesignError:
            pass
    return render(request, "market/request.html", {
        "section": "my_services" if who == "provider" else "market", "item": item, "who": who,
        "actions": services.actions(request.user, item), "quote_form": QuoteForm(initial={"price": item.estimated_price}),
        "quotes": item.quotes.all(), "events": item.events.select_related("by"), "review": review,
        "review_form": ReviewForm() if who == "requester" and item.status == S.COMPLETED and review is None else None,
        "design_rows": design_rows, "design_colors": design_colors, "options": item.options.all(),
        "contact": item.status in (S.CONFIRMED, S.IN_PROGRESS, S.COMPLETED),
    })


@login_required
@require_POST
def request_action(request, pk):
    item = get_object_or_404(ServiceRequest.objects.select_related("service"), pk=pk)
    if not item.can_view(request.user):
        raise PermissionDenied("هالطلب مو لك.")
    action = request.POST.get("action", "")
    if not action and request.POST.get("to"):  # the older form posted a status name
        try:
            services.move(item, by=request.user, to=request.POST["to"], note=request.POST.get("note", ""))
        except services.MarketError as error:
            messages.error(request, str(error))
        return redirect(item)
    price = proposed_day = proposed_time = None
    if action == "quote":
        form = QuoteForm(request.POST)
        if not form.is_valid():
            messages.error(request, "تأكد من السعر والتاريخ.")
            return redirect(item)
        price, proposed_day, proposed_time = form.cleaned_data["price"], form.cleaned_data["proposed_day"], form.cleaned_data["proposed_time"]
    try:
        services.act(request.user, item, action, note=request.POST.get("note", ""), price=price, proposed_day=proposed_day,
                     proposed_time=proposed_time)
    except services.MarketError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "تحدّث الطلب.")
    return redirect(item)


request_move = request_action  # the older URL keeps working


@login_required
@require_POST
def review(request, pk):
    item = get_object_or_404(ServiceRequest.objects.select_related("service"), pk=pk)
    if not item.can_view(request.user):
        raise PermissionDenied("هالطلب مو لك.")
    form = ReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, "اختر تقييم من ١ إلى ٥.")
        return redirect(item)
    try:
        services.add_review(request.user, item, **form.cleaned_data)
    except services.MarketError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "شكرًا على تقييمك ⭐")
    return redirect(item)


@login_required
@require_POST
def review_reply(request, pk):
    item = get_object_or_404(ServiceReview.objects.select_related("request"), pk=pk)
    try:
        if request.POST.get("report"):
            services.report_review(request.user, item, request.POST.get("reason", ""))
            messages.info(request, "وصل بلاغك للإدارة.")
        else:
            services.respond_review(request.user, item, request.POST.get("response", ""))
            messages.success(request, "انحفظ ردك.")
    except services.MarketError as error:
        messages.error(request, str(error))
    return redirect(item.request)


# ---------------------------------------------------------------- provider

def _provider_only(request):
    if not services.can_provide(request.user):
        raise PermissionDenied("عرض الخدمات لمقدمي الخدمات وطاقم المباريات.")


def dashboard_context(user):
    """Everything on a provider's dashboard: requests waiting, upcoming bookings, listings, reviews, closed days."""
    incoming_qs = ServiceRequest.objects.filter(service__provider=user).select_related("service", "requester")
    today = timezone.localdate()
    avg, count = services.rating_for(provider=user)
    listings = list(_rated(user.services.all()).order_by("status", "-updated_at"))
    for item in listings:
        item.next_moves = [(to, services.LISTING_LABELS[to]) for to in services.LISTING_MOVES.get(item.status, ())]
    from professionals.models import ProRequest

    return {
        "services": listings,
        "pending": incoming_qs.filter(status__in=(S.PENDING, S.QUOTED)),
        "upcoming": incoming_qs.filter(status__in=(S.ACCEPTED, S.CONFIRMED, S.IN_PROGRESS)).order_by("needed_on", "start_time"),
        "completed": incoming_qs.filter(status=S.COMPLETED).order_by("-needed_on")[:10],
        "closed_count": incoming_qs.filter(status__in=(S.CANCELLED, S.DECLINED)).count(),
        "reviews": ServiceReview.objects.filter(provider=user).select_related("reviewer", "service", "request")[:8],
        "rating": avg, "reviews_count": count, "done": services.completed_count(user),
        "blocked": BlockedDay.objects.filter(provider=user, day__gte=today), "today": today,
        "crew_waiting": ProRequest.objects.filter(profile__user=user, status=ProRequest.Status.PENDING).count(),
        "crew_profiles": list(user.pro_profiles.all()),
    }


@login_required
def my_services(request):
    _provider_only(request)
    if request.user.is_provider:
        return redirect("player:home")  # a provider's home page is this dashboard
    return render(request, "market/mine.html", {"section": "my_services", **dashboard_context(request.user)})


@login_required
def service_form(request, pk=None):
    _provider_only(request)
    service = get_object_or_404(Service, pk=pk, provider=request.user) if pk else None
    categories = services.allowed_categories(request.user)
    initial = {}
    if service is None and request.GET.get("category") in categories:
        initial["category"] = request.GET["category"]
    form = ServiceForm(request.POST or None, request.FILES or None, instance=service, categories=categories, initial=initial)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        if service is None:
            item.status = Service.Status.PUBLISHED if request.POST.get("publish") else Service.Status.DRAFT
        try:
            services.save_listing(item, by=request.user)
        except services.MarketError as error:
            form.add_error(None, str(error))
        else:
            if service is not None:
                note = "انحفظت الخدمة."
            elif item.status == Service.Status.PUBLISHED:
                note = "انعرضت خدمتك في السوق! أضف صور من أعمالك وإضافات لو تبي."
            else:
                note = "انحفظت مسودة. انشرها لما تجهز."
            messages.success(request, note)
            return redirect("market:manage", item.pk)
    from .forms import CATEGORY_TEXT
    from .models import CATEGORY_FIELDS, Unit

    units = dict(Unit.choices)
    config = {cat: {"units": [[u, units[u]] for u in UNITS_BY_CATEGORY[cat]], "fields": sorted(CATEGORY_FIELDS[cat]),
                    "text": CATEGORY_TEXT.get(cat, {})} for cat in UNITS_BY_CATEGORY}
    return render(request, "market/form.html", {
        "section": "my_services" if service else "service_new", "form": form, "service": service, "category_config": config,
        "feature_groups": [(cat, form.FEATURE_TITLES[cat], options) for cat, options in form.FEATURES.items()],
        "chosen": form.chosen_category(), "chosen_features": form.chosen_features(),
    })


@login_required
def manage(request, pk):
    """One listing's gallery, add-ons and status."""
    _provider_only(request)
    service = get_object_or_404(Service.objects.select_related("pro_profile"), pk=pk, provider=request.user)
    return render(request, "market/manage.html", {
        "section": "my_services", "service": service, "images": service.images.all(), "options": service.options.filter(is_active=True),
        "moves": [(to, services.LISTING_LABELS[to]) for to in services.LISTING_MOVES.get(service.status, ())],
        "max_images": services.MAX_IMAGES,
    })


@login_required
@require_POST
def listing_action(request, pk, what):
    _provider_only(request)
    service = get_object_or_404(Service, pk=pk, provider=request.user)
    back = request.POST.get("back") == "mine"
    try:
        if what == "status":
            services.set_listing_status(service, by=request.user, to=request.POST.get("to", ""))
            messages.success(request, f"صارت الخدمة: {service.get_status_display()}.")
        elif what == "image":
            upload = request.FILES.get("image")
            if not upload:
                raise services.MarketError("اختر صورة.")
            services.add_image(service, by=request.user, upload=upload, caption=request.POST.get("caption", ""))
            messages.success(request, "انضافت الصورة.")
        elif what == "image_delete":
            services.remove_image(get_object_or_404(ServiceImage, pk=request.POST.get("image") or 0, service=service), by=request.user)
            messages.success(request, "انحذفت الصورة.")
        elif what == "option":
            raw = request.POST.get("price", "").strip()
            try:
                price = Decimal(raw) if raw else None
            except InvalidOperation as error:
                raise services.MarketError("السعر مو صحيح.") from error
            services.add_option(service, by=request.user, name=request.POST.get("name", ""), price=price)
            messages.success(request, "انضافت الإضافة.")
        elif what == "option_delete":
            services.remove_option(get_object_or_404(ServiceOption, pk=request.POST.get("option") or 0, service=service), by=request.user)
            messages.success(request, "انشالت الإضافة.")
        else:
            raise Http404
    except services.MarketError as error:
        messages.error(request, str(error))
    return redirect("market:mine" if back else "market:manage", *([] if back else [service.pk]))


@login_required
@require_POST
def availability(request):
    _provider_only(request)
    if request.POST.get("remove", "").isdigit():
        BlockedDay.objects.filter(provider=request.user, pk=int(request.POST["remove"])).delete()
        messages.success(request, "رجع اليوم متاح.")
    else:
        day = parse_date(request.POST.get("day", "") or "")
        try:
            if day is None:
                raise services.MarketError("اختر اليوم.")
            services.block_day(by=request.user, day=day, note=request.POST.get("note", ""))
        except services.MarketError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "انقفل اليوم، ما يوصلك عليه طلبات.")
    return redirect("market:mine")


@login_required
def incoming(request):
    """Every request on the provider's listings, filterable by status: the provider's booking history."""
    _provider_only(request)
    status = request.GET.get("status", "")
    items = ServiceRequest.objects.filter(service__provider=request.user).select_related("service", "requester")
    if status in S.values:
        items = items.filter(status=status)
    page = Paginator(items, 20).get_page(request.GET.get("page"))
    return render(request, "market/incoming.html", {"section": "incoming", "page": page, "status": status, "statuses": S.choices})
