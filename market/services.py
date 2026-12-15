from django.utils import timezone

from notifications.models import Notification
from notifications.services import notify

from .models import ServiceRequest


class MarketError(Exception):
    pass


S = ServiceRequest.Status

# Who may move a request from one status to the next.
PROVIDER_MOVES = {S.PENDING: (S.ACCEPTED, S.DECLINED), S.ACCEPTED: (S.COMPLETED, S.CANCELLED)}
REQUESTER_MOVES = {S.PENDING: (S.CANCELLED,), S.ACCEPTED: (S.CANCELLED,)}


def place_request(service, *, by, needed_on, details, today=None):
    today = today or timezone.localdate()
    if by.pk == service.provider_id:
        raise MarketError("ما تقدر تطلب خدمتك أنت.")
    if not service.is_active:
        raise MarketError("هالخدمة موقفة حاليًا.")
    if needed_on < today:
        raise MarketError("اختر تاريخ جاي.")
    request = ServiceRequest.objects.create(service=service, requester=by, needed_on=needed_on, details=details.strip())
    notify(
        service.provider, Notification.Kind.SERVICE, f"طلب جديد على {service}", f"{by} يحتاج الخدمة يوم {needed_on:%Y-%m-%d}.",
        request.get_absolute_url(), email=(f"طلب جديد على {service}", [f"{by} طلب خدمتك ليوم {needed_on:%Y-%m-%d}.", details.strip()[:300]], "رد على الطلب"),
    )
    return request


LABELS = {
    S.ACCEPTED: "انقبل طلبك ✅", S.DECLINED: "ما انقبل طلبك", S.COMPLETED: "اكتمل طلبك 🙌", S.CANCELLED: "انلغى الطلب",
}


def move(request, *, by, to, note=""):
    service = request.service
    if by.pk == service.provider_id:
        allowed = PROVIDER_MOVES.get(request.status, ())
        other = request.requester
    elif by.pk == request.requester_id:
        allowed = REQUESTER_MOVES.get(request.status, ())
        other = service.provider
    else:
        raise MarketError("هالطلب مو لك.")
    if to not in allowed:
        raise MarketError("ما تقدر تغيّر الطلب لهالحالة الحين.")
    request.status = to
    if note and by.pk == service.provider_id:
        request.provider_note = note.strip()[:300]
    request.save(update_fields=["status", "provider_note", "updated_at"])
    body = f"{service} — {request.get_status_display()}."
    if request.provider_note and by.pk == service.provider_id:
        body += f" {request.provider_note}"
    notify(other, Notification.Kind.SERVICE, LABELS[to], body, request.get_absolute_url())
    return request
