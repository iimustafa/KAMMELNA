import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

LINK = re.compile(r"\[([^\]\n]{1,120})\]\((/(?![/\\])[^\s)]{0,200})\)")
BOLD = re.compile(r"\*\*([^*\n]{1,200})\*\*")


@register.filter
def chat_format(text):
    """A small, safe subset of Markdown for assistant answers: site-relative links, bold, bullet lists, paragraphs.

    Everything is escaped first; only links that point inside the site ("/...") become anchors.
    """
    html = []
    in_list = False
    for raw in escape(text or "").split("\n"):
        line = LINK.sub(r'<a href="\2">\1</a>', raw.strip())
        line = BOLD.sub(r"<b>\1</b>", line)
        bullet = re.match(r"^([-•*]|\d+[.)])\s+(.*)$", line)
        if bullet:
            if not in_list:
                html.append("<ul>")
                in_list = True
            html.append(f"<li>{bullet.group(2)}</li>")
            continue
        if in_list:
            html.append("</ul>")
            in_list = False
        if line:
            html.append(f"<p>{line}</p>")
    if in_list:
        html.append("</ul>")
    return mark_safe("".join(html))
