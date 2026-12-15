"""Read-only tools the assistant uses to answer from KAMMELNA's own data. Each returns JSON-ready dicts.

The assistant never invents matches, prices or times: everything it says about them comes from here.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Avg, Count
from django.utils import timezone
from django.utils.formats import date_format

from accounts.models import SAUDI_CITIES
from matches.models import Level, Match, Participant
from market.models import Category, Service
from stadiums.models import PitchSize, Stadium
from teams.models import Team
from tournaments.models import Tournament

MAX_ROWS = 8

SIZES = {label: value for value, label in PitchSize.choices}
LEVELS = {value: label for value, label in Level.choices}


def _money(value):
    return float(value) if isinstance(value, Decimal) else value


def _when(dt):
    local = timezone.localtime(dt)
    return {"date": local.date().isoformat(), "day": date_format(local, "l"), "time": local.strftime("%H:%M")}


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolInputError(f"التاريخ '{value}' لازم يكون بصيغة YYYY-MM-DD.")


def _city(value):
    if not value:
        return None
    value = value.strip()
    if value in SAUDI_CITIES:
        return value
    match = next((c for c in SAUDI_CITIES if value in c or c in value), None)
    if match is None:
        raise ToolInputError(f"المدينة '{value}' مو من مدن كملنا. المدن: {'، '.join(SAUDI_CITIES)}")
    return match


class ToolInputError(ValueError):
    pass


# ---- Tools ----

def search_matches(user, city=None, district=None, date_from=None, date_to=None, level=None, pitch_size=None,
                   max_fee=None, min_spots=None):
    now = timezone.now()
    qs = Match.objects.upcoming(now).with_counts().select_related("stadium")
    if city:
        qs = qs.filter(stadium__city=_city(city))
    if district:
        qs = qs.filter(stadium__district__icontains=district.strip())
    start_day = _parse_date(date_from)
    end_day = _parse_date(date_to) or start_day
    tz = timezone.get_current_timezone()
    if start_day:
        qs = qs.filter(start__gte=datetime.combine(start_day, time.min, tz))
    if end_day:
        qs = qs.filter(start__lt=datetime.combine(end_day + timedelta(days=1), time.min, tz))
    if level:
        if level not in LEVELS:
            raise ToolInputError("المستوى لازم يكون beginner أو intermediate أو advanced.")
        qs = qs.filter(level__in=["any", level])
    if pitch_size:
        qs = qs.filter(stadium__size=pitch_size)
    if max_fee is not None:
        qs = qs.filter(fee__lte=max_fee)
    rows = []
    for match in qs.order_by("start")[:40]:
        if min_spots and match.spots_left < min_spots:
            continue
        rows.append({
            "id": match.pk, "title": match.display_title, "url": match.get_absolute_url(),
            "stadium": match.stadium.name, "city": match.stadium.city, "district": match.stadium.district,
            **_when(match.start), "level": LEVELS[match.level], "pitch": match.stadium.get_size_display(),
            "players_joined": match.joined_total, "capacity": match.capacity, "spots_left": match.spots_left,
            "fee_sar": _money(match.fee), "waiting_list": match.is_full,
        })
        if len(rows) == MAX_ROWS:
            break
    return {"count": len(rows), "matches": rows}


def search_stadiums(user, city=None, district=None, pitch_size=None, max_price_per_hour=None, date=None):
    qs = Stadium.objects.public()
    if city:
        qs = qs.filter(city=_city(city))
    if district:
        qs = qs.filter(district__icontains=district.strip())
    if pitch_size:
        qs = qs.filter(size=pitch_size)
    if max_price_per_hour is not None:
        qs = qs.filter(price_per_hour__lte=max_price_per_hour)
    qs = qs.annotate(rating=Avg("reviews__overall"), reviews_count=Count("reviews")).prefetch_related("working_hours")
    day = _parse_date(date)
    rows = []
    for stadium in qs.order_by("price_per_hour")[:MAX_ROWS]:
        row = {
            "id": stadium.pk, "name": stadium.name, "url": stadium.get_absolute_url(), "city": stadium.city,
            "district": stadium.district, "pitch": stadium.get_size_display(), "surface": stadium.get_surface_display(),
            "price_per_hour_sar": _money(stadium.price_per_hour), "amenities": stadium.amenities,
            "rating": round(stadium.rating, 1) if stadium.rating else None, "reviews": stadium.reviews_count,
        }
        if day:
            free = [s for s in stadium.slots_for(day) if s["available"]]
            row["free_slots_on_date"] = [timezone.localtime(s["start"]).strftime("%H:%M") for s in free][:12]
        rows.append(row)
    return {"count": len(rows), "stadiums": rows, "note": "كملنا فيها ملاعب كرة قدم بس."}


def stadium_free_slots(user, stadium_id, date):
    day = _parse_date(date)
    stadium = Stadium.objects.public().filter(pk=stadium_id).first()
    if stadium is None:
        raise ToolInputError("ما فيه ملعب معروض بهالرقم.")
    slots = [
        {"start": timezone.localtime(s["start"]).strftime("%H:%M"), "end": timezone.localtime(s["end"]).strftime("%H:%M"),
         "price_sar": _money(s["price"])}
        for s in stadium.slots_for(day) if s["available"]
    ]
    return {"stadium": stadium.name, "url": f"{stadium.get_absolute_url()}?date={day.isoformat()}", "date": day.isoformat(),
            "free_slots": slots}


def list_tournaments(user, city=None, open_only=True, pitch_size=None):
    qs = Tournament.objects.exclude(status=Tournament.Status.DRAFT).annotate(teams=Count("entries"))
    if open_only:
        qs = qs.filter(status=Tournament.Status.OPEN, registration_closes__gte=timezone.localdate())
    if city:
        qs = qs.filter(city=_city(city))
    if pitch_size:
        qs = qs.filter(size=pitch_size)
    return {"tournaments": [{
        "id": t.pk, "name": t.name, "url": t.get_absolute_url(), "city": t.city, "status": t.get_status_display(),
        "pitch": t.get_size_display(), "starts_on": t.starts_on.isoformat(), "registration_closes": t.registration_closes.isoformat(),
        "teams_registered": t.teams, "max_teams": t.max_teams, "min_players": t.min_players,
        "entry_fee_sar": _money(t.entry_fee), "prize": t.prize,
    } for t in qs.order_by("starts_on")[:MAX_ROWS]]}


def my_profile(user):
    from player.stats import summary

    profile = user.profile
    stats = summary(user)
    return {
        "name": user.get_full_name(), "city": profile.city, "position": profile.get_position_display(),
        "preferred_foot": profile.get_preferred_foot_display(), "self_level_1_to_5": profile.skill_level,
        "matches_played": stats["played"], "average_rating_from_players": stats["rating"],
        "ratings_count": stats["ratings_count"], "mvp_awards": stats["mvp"], "attendance_percent": stats["attendance"],
        "teams": stats["teams"],
        "recent_comments": list(user.ratings_received.exclude(comment="").values_list("comment", flat=True)[:5]),
        "recent_matches": [{
            "title": e.match.display_title, "stadium": e.match.stadium.name, **_when(e.match.start),
            "attended": not e.no_show, "url": e.match.get_absolute_url(),
        } for e in Participant.objects.filter(player=user, status=Participant.Status.JOINED, match__end__lt=timezone.now(),
                                              match__status=Match.Status.OPEN)
          .select_related("match__stadium").order_by("-match__start")[:5]],
    }


def my_schedule(user):
    from player.stats import upcoming

    return {"upcoming": [{
        "kind": "مباراة" if row["kind"] == "match" else "حجز ملعب", "title": row["title"], "place": str(row["place"]),
        **_when(row["start"]), "url": row["url"],
        "status": row["entry"].get_status_display() if row.get("entry") else row["booking"].state_label,
    } for row in upcoming(user, limit=10)]}


def my_teams(user):
    teams = Team.objects.filter(memberships__player=user).annotate(members=Count("memberships"))
    return {"teams": [{"id": t.pk, "name": t.name, "city": t.city, "members": t.members, "i_am_captain": t.captain_id == user.pk,
                       "url": t.get_absolute_url()} for t in teams]}


def search_services(user, category=None, city=None):
    qs = Service.objects.active().select_related("provider")
    if category:
        qs = qs.filter(category=category)
    if city:
        qs = qs.filter(city=_city(city))
    return {"services": [{
        "id": s.pk, "title": s.title, "category": s.get_category_display(), "city": s.city,
        "price_sar": _money(s.price), "unit": s.get_unit_display(), "provider": str(s.provider), "url": s.get_absolute_url(),
    } for s in qs[:MAX_ROWS]]}


def match_details(user, match_id):
    match = Match.objects.with_counts().select_related("stadium", "organizer").filter(pk=match_id).first()
    if match is None:
        raise ToolInputError("ما فيه مباراة بهالرقم.")
    mine = match.participants.filter(player=user).exclude(status__in=["left", "removed"]).first()
    return {
        "id": match.pk, "title": match.display_title, "url": match.get_absolute_url(),
        "status": match.get_status_display(), "started_or_finished": match.has_started(timezone.now()),
        "stadium": match.stadium.name, "city": match.stadium.city, "district": match.stadium.district,
        **_when(match.start), "end_time": timezone.localtime(match.end).strftime("%H:%M"),
        "level": LEVELS[match.level], "pitch": match.stadium.get_size_display(),
        "players_joined": match.joined_total, "capacity": match.capacity, "spots_left": match.spots_left,
        "waiting_list": match.waiting_count if match.waiting_count is not None else match.waiting().count(),
        "fee_sar": _money(match.fee), "organizer": match.organizer.get_full_name() or match.organizer.username,
        "i_am_organizer": match.organizer_id == user.pk,
        "my_status": mine.get_status_display() if mine else "مو مسجّل",
        "teams_confirmed": match.participants.filter(status=Participant.Status.JOINED).exclude(side="").exists(),
    }


def team_details(user, team_id):
    team = Team.objects.filter(pk=team_id).select_related("captain").first()
    if team is None:
        raise ToolInputError("ما فيه فريق بهالرقم.")
    is_member = team.memberships.filter(player=user).exists()
    data = {
        "id": team.pk, "name": team.name, "city": team.city, "url": team.get_absolute_url(),
        "captain": team.captain.get_full_name() or team.captain.username, "members_count": team.memberships.count(),
        "open_to_join": team.is_open, "i_am_member": is_member,
        "tournaments": [{"name": e.tournament.name, "status": e.tournament.get_status_display(),
                         "starts_on": e.tournament.starts_on.isoformat(), "url": e.tournament.get_absolute_url()}
                        for e in team.tournament_entries.select_related("tournament").order_by("-tournament__starts_on")[:5]],
    }
    if is_member:  # member names are only shown to the team itself
        data["members"] = [{"name": m.player.get_full_name() or m.player.username,
                            "position": m.player.profile.get_position_display() if hasattr(m.player, "profile") else ""}
                           for m in team.memberships.select_related("player__profile")]
        data["upcoming_team_matches"] = [{
            "title": m.display_title, "stadium": m.stadium.name, **_when(m.start), "url": m.get_absolute_url(),
        } for m in Match.objects.upcoming().filter(team=team).select_related("stadium").order_by("start")[:5]]
    return data


def platform_help(user, topic):
    """Fixed facts about how KAMMELNA works. Written from the real rules in the code, not generated."""
    cancel = settings.BOOKING_CANCEL_HOURS
    topics = {
        "booking": [
            "تحجز من صفحة الملعب: تختار اليوم ثم الوقت الفاضي وتأكد الحجز.",
            "الحجز يوصل لمالك الملعب ويأكده، وتوصلك إشعار بحالته.",
            "تقدر تشوف حجوزاتك من لوحة اللاعب.",
        ],
        "cancellation": [
            f"إلغاء حجز الملعب مسموح قبل الموعد بعدد ساعات يحدده كل ملعب (الافتراضي {cancel} ساعات). بعدها تواصل مع الملعب.",
            "لو انلغى الحجز تنلغي المباراة المفتوحة عليه ويوصل إشعار للاعبين.",
            "المنظم يقدر يلغي مباراته، وبعدها يقدر يفتحها من جديد من صفحة الحجز.",
        ],
        "joining": [
            "تنضم لمباراة من صفحتها بزر الانضمام. لو كانت مكتملة تدخل قائمة الانتظار وتنضم تلقائيًا أول ما يفضى مكان.",
            "ما تقدر تنضم لمباراتين بنفس الوقت، ولا بعد ما تبدأ المباراة.",
            "تقدر تنسحب قبل بداية المباراة. المنظم ما ينسحب، يلغي المباراة بدال كذا.",
            "رمز الحضور (QR) في صفحة المباراة، توريه للمنظم أول ما توصل.",
        ],
        "ratings": [
            "التقييم يفتح بعد نهاية المباراة ويقفل بعد يومين.",
            "تقيّم بس اللاعبين اللي لعبت معهم، من ١ إلى ٥، ومرة وحدة لكل لاعب في المباراة.",
            "تقدر تصوّت لأفضل لاعب (MVP) في نفس الفترة.",
        ],
        "tournaments": [
            "تسجيل الفريق في البطولة يكون من قائد الفريق، والتسجيل مفتوح لين تاريخ إغلاق التسجيل.",
            "لازم يكون في الفريق الحد الأدنى من اللاعبين اللي تحدده البطولة، وما يتجاوز عدد الفرق الحد الأعلى.",
        ],
        "teams": [
            "تقدر تسوي فريق وتصير قائده، والفريق ممكن يكون مفتوح لأي لاعب أو بالدعوة بس.",
            "المنظم يوزع لاعبي المباراة على فرق متوازنة من صفحة «وزّع الفرق»، والتوزيع ما يطلع للاعبين إلا بعد ما يعتمده.",
        ],
    }
    if topic not in topics:
        raise ToolInputError(f"المواضيع المتاحة: {'، '.join(topics)}")
    return {"topic": topic, "facts": topics[topic]}


# ---- Definitions sent to the model ----

_date = {"type": "string", "description": "YYYY-MM-DD"}
_city_prop = {"type": "string", "description": "اسم المدينة بالعربي، مثل الرياض"}
_size = {"type": "string", "enum": [v for v, _ in PitchSize.choices], "description": "5=خماسي 6=سداسي 7=سباعي 8=ثماني 11=ملعب كامل"}

TOOLS = [
    {
        "name": "search_matches",
        "description": "Search open football matches players can join on KAMMELNA (upcoming only). Returns time, place, "
                       "level, spots left, fee and the match page URL. Use for any question about matches to play.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "city": _city_prop, "district": {"type": "string"}, "date_from": _date,
            "date_to": {**_date, "description": "YYYY-MM-DD, inclusive. Omit for a single day (= date_from)."},
            "level": {"type": "string", "enum": ["beginner", "intermediate", "advanced"]}, "pitch_size": _size,
            "max_fee": {"type": "number", "description": "Highest fee per player in SAR"},
            "min_spots": {"type": "integer", "description": "Need at least this many free spots"},
        }},
    },
    {
        "name": "search_stadiums",
        "description": "Search football stadiums to book. Give a date to also get that day's free start times. "
                       "KAMMELNA has football pitches only (no padel, basketball, etc.).",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "city": _city_prop, "district": {"type": "string"}, "pitch_size": _size,
            "max_price_per_hour": {"type": "number"}, "date": _date,
        }},
    },
    {
        "name": "stadium_free_slots",
        "description": "Free booking slots with prices for one stadium on one date.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["stadium_id", "date"],
                         "properties": {"stadium_id": {"type": "integer"}, "date": _date}},
    },
    {
        "name": "list_tournaments",
        "description": "Tournaments on KAMMELNA. By default only those open for registration.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "city": _city_prop, "open_only": {"type": "boolean"}, "pitch_size": _size,
        }},
    },
    {
        "name": "my_profile",
        "description": "The signed-in player's own profile and stats: position, level, matches played, average rating "
                       "from other players, MVP awards, attendance and recent comments. Use for advice about improving.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "my_schedule",
        "description": "The signed-in player's upcoming matches and stadium bookings.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "my_teams",
        "description": "Teams the signed-in player belongs to, with member counts.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "search_services",
        "description": "Sports services in the marketplace: photographers, referees, commentators, kit designers.",
        "input_schema": {"type": "object", "additionalProperties": False, "properties": {
            "category": {"type": "string", "enum": [v for v, _ in Category.choices]}, "city": _city_prop,
        }},
    },
    {
        "name": "match_details",
        "description": "Full details of one match by id: time, place, players joined, spots, waiting list, fee, "
                       "organizer, and the signed-in player's own status in it.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["match_id"],
                         "properties": {"match_id": {"type": "integer"}}},
    },
    {
        "name": "team_details",
        "description": "One team by id: captain, member count, tournaments. If the signed-in player is a member, also "
                       "the member list and the team's upcoming matches.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["team_id"],
                         "properties": {"team_id": {"type": "integer"}}},
    },
    {
        "name": "platform_help",
        "description": "Official rules of KAMMELNA for a topic. Use for any 'how do I / can I / what is the rule' question "
                       "about booking, cancellation, joining matches, ratings, tournaments or teams.",
        "input_schema": {"type": "object", "additionalProperties": False, "required": ["topic"], "properties": {
            "topic": {"type": "string", "enum": ["booking", "cancellation", "joining", "ratings", "tournaments", "teams"]},
        }},
    },
]

FUNCTIONS = {
    "search_matches": search_matches, "search_stadiums": search_stadiums, "stadium_free_slots": stadium_free_slots,
    "list_tournaments": list_tournaments, "my_profile": my_profile, "my_schedule": my_schedule, "my_teams": my_teams,
    "search_services": search_services, "match_details": match_details, "team_details": team_details,
    "platform_help": platform_help,
}

_ALLOWED = {tool["name"]: set(tool["input_schema"]["properties"]) for tool in TOOLS}


def run(user, name, arguments):
    """Run one tool call. Returns (json_text, is_error)."""
    import json

    if name not in FUNCTIONS:
        return f"Unknown tool {name}", True
    if not isinstance(arguments, dict) or set(arguments) - _ALLOWED[name]:
        return f"Invalid arguments for {name}: {arguments}", True
    try:
        result = FUNCTIONS[name](user, **arguments)
    except (ToolInputError, TypeError, ValueError) as error:
        return str(error), True
    return json.dumps(result, ensure_ascii=False, default=str), False
