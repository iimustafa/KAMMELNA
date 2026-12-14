from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def riyals(value):
    """Whole riyals with thousands separators: 83760 -> 83,760."""
    try:
        amount = Decimal(value or 0).quantize(Decimal("1"))
    except (InvalidOperation, TypeError, ValueError):
        return value
    return f"{amount:,}"
