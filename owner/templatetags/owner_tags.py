from django import template
from django.utils import timezone

from bookings.models import Booking

register = template.Library()


@register.simple_tag
def pending_requests(user):
    """Booking requests waiting for this owner's answer (the sidebar badge)."""
    if not user.is_authenticated:
        return 0
    return Booking.objects.filter(stadium__owner=user, status=Booking.Status.PENDING, start__gt=timezone.now()).count()


@register.filter
def stars(value):
    """4.3 -> ★★★★☆ (rounded to whole stars)."""
    if value is None:
        return ""
    full = max(0, min(5, round(value)))
    return "★" * full + "☆" * (5 - full)


@register.filter
def get_item(mapping, key):
    return mapping.get(key) if mapping else None
