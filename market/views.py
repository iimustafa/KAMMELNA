from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import SAUDI_CITIES

from . import services
from .models import Category, Service, ServiceRequest


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ("category", "title", "city", "price", "unit", "description", "image", "is_active")
        widgets = {"description": forms.Textarea(attrs={"rows": 4}), "image": forms.FileInput(attrs={"accept": "image/*"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["city"].choices = [("", "اختر المدينة")] + [c for c in self.fields["city"].choices if c[0]]


class RequestForm(forms.ModelForm):
    class Meta:
        model = ServiceRequest
        fields = ("needed_on", "details")
        widgets = {
            "needed_on": forms.DateInput(attrs={"type": "date"}),
            "details": forms.Textarea(attrs={"rows": 3, "placeholder": "مثلاً: تصوير مباراة خماسي ساعة ونص، ملعب النخبة، الساعة ٩ بالليل."}),
        }


def can_provide(user):
    return user.is_authenticated and (user.is_provider or user.is_staff)


def service_list(request):
    category = request.GET.get("category", "")
    city = request.GET.get("city", "")
    q = request.GET.get("q", "").strip()
    services_qs = Service.objects.active().select_related("provider")
    if category in Category.values:
        services_qs = services_qs.filter(category=category)
    if city:
        services_qs = services_qs.filter(city=city)
    if q:
        services_qs = services_qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    page = Paginator(services_qs, 12).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "market/list.html", {
        "section": "market", "page": page, "query": query.urlencode(), "categories": Category.choices, "category": category, "city": city,
        "cities": SAUDI_CITIES, "q": q, "is_provider": can_provide(request.user),
    })


def service_detail(request, pk):
    service = get_object_or_404(Service.objects.select_related("provider", "provider__profile"), pk=pk)
    if not service.is_active and request.user.pk != service.provider_id:
        raise PermissionDenied("الخدمة موقفة.")
    form = None
    if request.user.is_authenticated and request.user.pk != service.provider_id:
        form = RequestForm(request.POST or None, initial={"needed_on": timezone.localdate()})
        if request.method == "POST" and form.is_valid():
            try:
                item = services.place_request(service, by=request.user, **form.cleaned_data)
            except services.MarketError as error:
                messages.error(request, str(error))
            else:
                messages.success(request, "وصل طلبك لمقدم الخدمة! تابعه من طلباتي.")
                return redirect(item)
    return render(request, "market/detail.html", {"section": "market", "service": service, "form": form})


@login_required
def my_requests(request):
    sent = ServiceRequest.objects.filter(requester=request.user).select_related("service", "service__provider")
    received = ServiceRequest.objects.filter(service__provider=request.user).select_related("service", "requester") if can_provide(request.user) else None
    return render(request, "market/requests.html", {"section": "market", "sent": sent, "received": received})


@login_required
def request_detail(request, pk):
    item = get_object_or_404(ServiceRequest.objects.select_related("service", "service__provider", "requester"), pk=pk)
    if not item.can_view(request.user):
        raise PermissionDenied("هالطلب مو لك.")
    is_provider = request.user.pk == item.service.provider_id
    moves = services.PROVIDER_MOVES if is_provider else services.REQUESTER_MOVES
    labels = {"accepted": "اقبل الطلب", "declined": "اعتذر عن الطلب", "completed": "الطلب اكتمل", "cancelled": "ألغِ الطلب"}
    actions = [(to, labels[to]) for to in moves.get(item.status, ())]
    return render(request, "market/request.html", {"section": "market", "item": item, "is_provider": is_provider, "actions": actions})


@login_required
@require_POST
def request_move(request, pk):
    item = get_object_or_404(ServiceRequest.objects.select_related("service"), pk=pk)
    try:
        services.move(item, by=request.user, to=request.POST.get("to", ""), note=request.POST.get("note", ""))
    except services.MarketError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"صار الطلب: {item.get_status_display()}.")
    return redirect(item)


@login_required
def my_services(request):
    if not can_provide(request.user):
        raise PermissionDenied("عرض الخدمات لحسابات مقدمي الخدمات.")
    return render(request, "market/mine.html", {
        "section": "my_services", "services": request.user.services.all(),
        "pending": ServiceRequest.objects.filter(service__provider=request.user, status=ServiceRequest.Status.PENDING).count(),
    })


@login_required
def service_form(request, pk=None):
    if not can_provide(request.user):
        raise PermissionDenied("عرض الخدمات لحسابات مقدمي الخدمات.")
    service = get_object_or_404(Service, pk=pk, provider=request.user) if pk else None
    form = ServiceForm(request.POST or None, request.FILES or None, instance=service)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.provider = request.user
        item.save()
        messages.success(request, "انحفظت الخدمة." if service else "انعرضت خدمتك في السوق!")
        return redirect("market:mine")
    return render(request, "market/form.html", {"section": "my_services", "form": form, "service": service})
