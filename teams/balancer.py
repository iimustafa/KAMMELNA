"""Smart team balancer: split players into even teams, score the split, and suggest improvements.

Everything here is plain, deterministic Python. No AI model does the maths, so the same players always give the
same answer (unless a ``seed`` asks for an alternative), and every number on screen can be explained.

Strength (0–100) of a player
    Starts from the level they set in their profile (1–5 → 20–100). Once other players have rated them after
    matches, the average rating blends in, weighing 7% per rating up to 70% at 10 ratings. A missing level counts
    as 3 (average); missing ratings leave the profile level on its own.

Splitting
    1. Goalkeepers first, each to the team with the fewest keepers, so no team gets two before another has one.
    2. The rest, strongest first, each to the weakest team that still has room (sizes differ by one at most).
    3. Local search: swap pairs of players between teams while that lowers the cost (strength gap, position
       spread, size difference), until no swap helps.

Balance score (0–100, higher is better): see ``score()``.
"""
import random
from dataclasses import dataclass, field
from itertools import combinations, product

from django.db.models import Avg, Count

POSITIONS = ("gk", "def", "mid", "fwd")
POSITION_LABELS = {"gk": "حارس", "def": "دفاع", "mid": "وسط", "fwd": "هجوم", "": "بدون مركز"}
TEAM_NAMES = ("الفريق الأول", "الفريق الثاني", "الفريق الثالث", "الفريق الرابع")
TEAM_KEYS = ("A", "B", "C", "D")
MAX_TEAMS = 4
MIN_PLAYERS = 4

PRIORITIES = {
    "level": ("توازن المستوى أول", 1.0, 0.4),
    "positions": ("توزيع المراكز أول", 0.6, 1.4),
}


@dataclass
class Player:
    key: int
    name: str
    skill: int
    rating: float | None
    ratings_count: int
    position: str
    user: object = None

    @property
    def strength(self):
        """0–100. Ratings from other players weigh more as they pile up (up to 70% at 10+ ratings)."""
        base = self.skill / 5
        if self.rating is None:
            return round(base * 100, 1)
        weight = min(self.ratings_count, 10) * 0.07
        return round(((1 - weight) * base + weight * self.rating / 5) * 100, 1)

    @property
    def position_label(self):
        return POSITION_LABELS.get(self.position, POSITION_LABELS[""])


@dataclass
class Side:
    name: str
    players: list = field(default_factory=list)
    key: str = ""

    @property
    def total(self):
        return round(sum(p.strength for p in self.players), 1)

    @property
    def average(self):
        return round(self.total / len(self.players), 1) if self.players else 0

    def count(self, position):
        return sum(1 for p in self.players if p.position == position)

    @property
    def positions(self):
        return [(POSITION_LABELS[pos], self.count(pos)) for pos in (*POSITIONS, "") if self.count(pos)]

    def sort(self):
        self.players.sort(key=lambda p: (POSITIONS.index(p.position) if p.position in POSITIONS else 9, -p.strength, p.key))


def players_from_users(users, key=None):
    """Build balancer players from users (with profiles), adding their average rating from matches."""
    from matches.models import PlayerRating

    users = list(users)
    stats = {
        row["rated"]: row
        for row in PlayerRating.objects.filter(rated__in=users).values("rated").annotate(avg=Avg("score"), n=Count("pk"))
    }
    result = []
    for user in users:
        profile = getattr(user, "profile", None)
        row = stats.get(user.pk)
        result.append(Player(
            key=key(user) if key else user.pk,
            name=user.get_full_name() or user.username,
            skill=getattr(profile, "skill_level", 3) or 3,
            rating=float(row["avg"]) if row else None,
            ratings_count=row["n"] if row else 0,
            position=getattr(profile, "position", "") or "",
            user=user,
        ))
    return result


def team_options(count):
    """The team counts ``count`` players allow: 2 teams from 4 players, more teams with 3+ players each."""
    if count < MIN_PLAYERS:
        return []
    return [n for n in range(2, MAX_TEAMS + 1) if n == 2 or count >= n * 3]


def _cost(sides, level_weight, position_weight):
    averages = [s.average for s in sides]
    size = sum(len(s.players) for s in sides) or 1
    gap = (max(s.total for s in sides) - min(s.total for s in sides)) / size
    avg_gap = max(averages) - min(averages)
    spread = sum(max(s.count(pos) for s in sides) - min(s.count(pos) for s in sides) for pos in POSITIONS)
    sizes = max(len(s.players) for s in sides) - min(len(s.players) for s in sides)
    return level_weight * (gap + avg_gap) + position_weight * spread * 4 + max(sizes - 1, 0) * 100


def balance_teams(players, teams=2, priority="level", seed=None):
    """Split ``players`` into ``teams`` sides and return them in team order.

    ``seed`` (any int) gives an alternative split of similar quality, for "regenerate". None gives the best
    deterministic split, so the same players always get the same teams.
    """
    teams = max(2, min(int(teams), MAX_TEAMS))
    _, level_weight, position_weight = PRIORITIES.get(priority, PRIORITIES["level"])
    sides = [Side(TEAM_NAMES[i], key=TEAM_KEYS[i]) for i in range(teams)]
    rng = random.Random(seed) if seed is not None else None

    def order(p):
        jitter = rng.uniform(-12, 12) if rng else 0  # an alternative still starts from a sensible order
        return (p.position != "gk", -(p.strength + jitter), p.key)

    room = -(-len(players) // teams)  # ceil, so sizes differ by one at most
    for player in sorted(players, key=order):
        open_sides = [s for s in sides if len(s.players) < room]
        if player.position == "gk":
            target = min(open_sides, key=lambda s: (s.count("gk"), s.total, len(s.players)))
        else:
            target = min(open_sides, key=lambda s: (s.total, len(s.players)))
        target.players.append(player)

    # Swap pairs between any two teams while it helps.
    improved = True
    while improved:
        improved = False
        best = _cost(sides, level_weight, position_weight)
        for x, y in combinations(sides, 2):
            for i, j in product(range(len(x.players)), range(len(y.players))):
                x.players[i], y.players[j] = y.players[j], x.players[i]
                if _cost(sides, level_weight, position_weight) + 1e-9 < best:
                    improved = True
                    break
                x.players[i], y.players[j] = y.players[j], x.players[i]
            if improved:
                break

    for side in sides:
        side.sort()
    return sides


def balance(players, priority="level"):
    """Two-team split: (side_a, side_b, gap_percent). Used by the team page."""
    a, b = balance_teams(players, 2, priority)
    return a, b, score([a, b])["gap_percent"]


def score(sides):
    """An objective 0–100 balance score and the facts behind it.

    Starts at 100 and loses:
      - 2 points per 1% gap between the strongest and weakest team average,
      - 3 points per outfield position (defence, midfield, attack) whose counts differ by 2 or more between teams,
      - 10 points per player of size difference beyond the one an odd count makes unavoidable,
      - 10 points if goalkeepers are spread unevenly.
    """
    averages = [s.average for s in sides]
    top = max(averages) or 1
    gap_percent = round((max(averages) - min(averages)) / top * 100, 1)
    sizes = [len(s.players) for s in sides]
    size_extra = max(max(sizes) - min(sizes) - 1, 0)
    keepers = [s.count("gk") for s in sides]
    total_keepers = sum(keepers)
    keepers_even = max(keepers) - min(keepers) <= (0 if total_keepers % len(sides) == 0 else 1)
    spread = {pos: max(s.count(pos) for s in sides) - min(s.count(pos) for s in sides) for pos in ("def", "mid", "fwd")}
    uneven = [POSITION_LABELS[p] for p, v in spread.items() if v > 1]
    points = 100 - gap_percent * 2 - len(uneven) * 3 - size_extra * 10 - (0 if keepers_even else 10)
    value = max(0, min(100, round(points)))

    if total_keepers == 0:
        keepers_text = "ما فيه حراس مسجلين"
    elif keepers_even:
        keepers_text = "موزعين بالتساوي"
    else:
        keepers_text = "مو موزعين بالتساوي"
    if max(sizes) == min(sizes):
        sizes_text = "متساوية"
    elif not size_extra:
        sizes_text = "فرق لاعب واحد لأن العدد ما يتقسم بالتساوي"
    else:
        sizes_text = "غير متساوية"
    return {
        "value": value,
        "label": "متوازن جدًا" if value >= 90 else "متوازن" if value >= 75 else "متقارب" if value >= 60 else "فيه فرق",
        "gap_percent": gap_percent,
        "average_gap": round(max(averages) - min(averages), 1),
        "total_gap": round(max(s.total for s in sides) - min(s.total for s in sides), 1),
        "teams": [{"name": s.name, "total": s.total, "average": s.average, "size": len(s.players),
                   "keepers": s.count("gk")} for s in sides],
        "sizes_equal": max(sizes) == min(sizes),
        "sizes_text": sizes_text,
        "keepers_even": keepers_even,
        "keepers_text": keepers_text,
        "uneven_positions": uneven,
    }


def best_swap(sides):
    """The single swap between the strongest and the weakest team that narrows their gap the most, or None."""
    strong = max(sides, key=lambda s: s.average)
    weak = min(sides, key=lambda s: s.average)
    if strong is weak or not strong.players or not weak.players:
        return None
    current = strong.average - weak.average
    best = None
    for a, b in product(strong.players, weak.players):
        if (a.position == "gk") != (b.position == "gk"):
            continue  # don't trade a keeper for an outfield player
        delta = a.strength - b.strength
        if delta <= 0:
            continue
        new_gap = abs((strong.total - delta) / len(strong.players) - (weak.total + delta) / len(weak.players))
        if new_gap < current - 0.5 and (best is None or new_gap < best[2]):
            best = (a, b, new_gap)
    if best is None:
        return None
    return {"from": strong, "to": weak, "out": best[0], "in": best[1], "gap": round(best[2], 1), "now": round(current, 1)}


def recommendations(sides, waiting=()):
    """Plain-language suggestions from the actual split: a list of {"kind", "text"}.

    ``waiting``: balancer Players on the match's waiting list, who could fill a gap (e.g. a goalkeeper).
    """
    tips = []
    waiting_keepers = [p for p in waiting if p.position == "gk"]
    if sum(s.count("gk") for s in sides) == 0:
        text = "ما فيه حارس مسجل في أي فريق. اتفقوا على حارس بالدور، أو خلّ أحد يحدد مركزه «حارس» في ملفه."
        if waiting_keepers:
            text += f" وفي قائمة الانتظار حارس: {waiting_keepers[0].name}."
        tips.append({"kind": "keeper", "text": text})
    else:
        for side in sides:
            if side.count("gk"):
                continue
            spare = next((s for s in sides if s.count("gk") > 1), None)
            if spare:
                text = f"{side.name} بدون حارس و{spare.name} عنده {spare.count('gk')}. انقل حارس منهم."
            elif waiting_keepers:
                text = f"{side.name} بدون حارس، وفي قائمة الانتظار حارس ({waiting_keepers[0].name}). لو انسحب أحد يدخل مكانه."
            else:
                text = f"{side.name} بدون حارس. اتفقوا على حارس بالدور بين لاعبينه."
            tips.append({"kind": "keeper", "text": text})

    if sum(s.count("def") for s in sides) >= len(sides):
        rich = max(sides, key=lambda s: s.count("def"))
        for side in sides:
            if side.count("def") == 0 and rich.count("def") > 1:
                tips.append({"kind": "defense", "text": f"{side.name} ما فيه مدافع، و{rich.name} فيه {rich.count('def')}. بدّل مدافع منهم بلاعب من مركز ثاني."})
    elif sum(s.count("def") for s in sides) == 0 and sum(len(s.players) for s in sides) >= 8:
        tips.append({"kind": "defense", "text": "ما فيه ولا مدافع مسجل. يفضّل كل فريق يحدد لاعب يرجع للدفاع."})

    no_position = [p for s in sides for p in s.players if not p.position]
    if no_position:
        names = "، ".join(p.name for p in no_position[:3]) + (" وغيرهم" if len(no_position) > 3 else "")
        tips.append({"kind": "positions", "text": f"{len(no_position)} لاعب بدون مركز ({names}). لو حددوا مراكزهم في ملفاتهم يصير التوزيع أدق."})

    facts = score(sides)
    swap = best_swap(sides)
    if facts["gap_percent"] > 8 and swap:
        tips.append({"kind": "swap", "text": (
            f"فيه فرق في القوة ({facts['gap_percent']}%). لو بدّلت {swap['out'].name} من {swap['from'].name} "
            f"بـ{swap['in'].name} من {swap['to'].name}، ينزل فرق المتوسط من {swap['now']} إلى {swap['gap']}."
        )})

    reasons = [f"فرق متوسط القوة {facts['average_gap']} من ١٠٠ ({facts['gap_percent']}%)",
               f"أعداد اللاعبين {facts['sizes_text']}", f"الحراس {facts['keepers_text']}"]
    if not facts["uneven_positions"]:
        reasons.append("المراكز موزعة بشكل متقارب")
    else:
        reasons.append("فيه فرق في توزيع: " + "، ".join(facts["uneven_positions"]))
    tips.append({"kind": "why", "text": "ليش هالتوزيع: " + "، ".join(reasons) + "."})
    return tips
