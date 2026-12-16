"""What goes on a poster, read from the database only. Nothing here is generated or guessed.

Each builder returns a PosterData: the lines the renderer draws, plus a fingerprint of them, so a saved poster
can tell when the match or tournament changed after it was made.
"""
import hashlib
import json
from dataclasses import asdict, dataclass, field

from django.conf import settings
from django.utils import timezone
from django.utils.formats import date_format

from matches.models import Level


@dataclass
class PosterData:
    kind: str                 # "match" or "tournament"
    badge: str                # small label above the title
    title: str
    date_big: str             # e.g. "20" (day of month, drawn in the digits font)
    date_small: str           # e.g. "الجمعة · ديسمبر"
    time: str                 # e.g. "8:00 م – 9:00 م" (empty for tournaments)
    facts: list = field(default_factory=list)   # [(label, value)] shown as rows
    stat: tuple = ("", "", 0.0)                 # (big number, caption, fill 0..1) e.g. spots left
    price: str = ""
    url: str = ""             # full link, drawn as a QR code
    action: str = ""          # the line under the price, e.g. "امسح الكود وانضم"
    cancelled: bool = False

    @property
    def fingerprint(self):
        raw = json.dumps(asdict(self), ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _money(value):
    """Decimal SAR amount -> "25 ر.س", or "مجانًا" for zero."""
    return f"{value.normalize():f} ر.س" if value else "مجانًا"


def _clock(dt):
    local = timezone.localtime(dt)
    hour = local.hour % 12 or 12
    return f"{hour}:{local:%M} {'ص' if local.hour < 12 else 'م'}"


def _link(path):
    return settings.SITE_URL.rstrip("/") + path


def match_data(match):
    stadium = match.stadium
    start = timezone.localtime(match.start)
    joined, capacity = match.joined_total, match.capacity
    left = max(capacity - joined, 0)
    level = dict(Level.choices).get(match.level, "")
    facts = [
        ("الملعب", stadium.name),
        ("المكان", "، ".join(x for x in (stadium.city, stadium.district) if x)),
        ("نوع الملعب", stadium.get_size_display()),
        ("المستوى", level),
    ]
    if match.team_id:
        facts.append(("الفريق", match.team.name))
    return PosterData(
        kind="match",
        badge="مباراة ملغية" if not match.is_open else ("مكتملة · قائمة انتظار" if left == 0 else "مباراة مفتوحة"),
        title=match.display_title,
        date_big=str(start.day),
        date_small=f"{date_format(start, 'l')} · {date_format(start, 'F')}",
        time=f"{_clock(match.start)} – {_clock(match.end)}",
        facts=[f for f in facts if f[1]],
        stat=(str(left), "مكان باقي" if left != 1 else "مكان واحد باقي", joined / capacity if capacity else 0),
        price=_money(match.fee),
        url=_link(match.get_absolute_url()),
        action="امسح الكود للتفاصيل" if not match.is_open else ("امسح الكود وادخل قائمة الانتظار" if left == 0 else "امسح الكود وانضم"),
        cancelled=not match.is_open,
    )


def tournament_data(tournament):
    starts = tournament.starts_on
    teams = tournament.approved_entries().count()
    registering = tournament.registration_open()
    facts = [
        ("المدينة", tournament.city),
        ("الملعب", tournament.stadium.name if tournament.stadium_id else ""),
        ("نوع الملعب", tournament.get_size_display()),
        ("آخر يوم للتسجيل", f"{date_format(tournament.registration_closes, 'l')} {tournament.registration_closes:%d/%m}"
                            if registering else ""),
        ("اللاعبين", f"{tournament.min_players} لاعبين على الأقل لكل فريق"),
        ("الجائزة", tournament.prize),
    ]
    if tournament.champion_id:
        facts.insert(0, ("البطل", tournament.champion.team.name))
    status_badge = {
        "open": "التسجيل مفتوح", "ongoing": "البطولة جارية", "finished": "انتهت البطولة", "draft": "مسودة",
    }[tournament.status]
    return PosterData(
        kind="tournament",
        badge=f"بطولة · {status_badge}",
        title=tournament.name,
        date_big=str(starts.day),
        date_small=f"{date_format(starts, 'l')} · {date_format(starts, 'F')} {starts.year}",
        time="",
        facts=[f for f in facts if f[1]],
        stat=(f"{teams}/{tournament.max_teams}", "فريق مسجل", teams / tournament.max_teams if tournament.max_teams else 0),
        price=_money(tournament.entry_fee) + (" للفريق" if tournament.entry_fee else ""),
        url=_link(tournament.get_absolute_url()),
        action="امسح الكود وسجّل فريقك" if registering else "امسح الكود وتابع البطولة",
    )
