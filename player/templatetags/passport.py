from django import template
from django.urls import reverse
from django.utils.html import format_html

from player import privacy

register = template.Library()


@register.simple_tag(takes_context=True)
def passport_href(context, person):
    """` href="/p/<username>/"` when the viewer may open this passport, otherwise nothing.

    A link without href is plain text, so a scout or a stranger never lands on a "private passport" page from a list.
    Visitors still get the link to a members-only passport: that page asks them to sign in.
    """
    request = context.get("request")
    viewer = getattr(request, "user", None)
    if person is None or viewer is None:
        return ""
    access = privacy.access(person, viewer)
    if access.allowed or access.reason == "login":
        return format_html(' href="{}"', reverse("passport", args=[person.username]))
    return ""
