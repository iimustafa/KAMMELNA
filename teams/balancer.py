"""Smart team balancer: split players into two even sides.

Each player gets a strength from their self-reported level (1–5) and, once they have them, the ratings other
players gave them. Goalkeepers are spread first, then players are placed strongest-first on the weaker side,
and finally pairs are swapped while that lowers the gap in strength and in positions.
"""
from dataclasses import dataclass, field
from itertools import product

from django.db.models import Avg, Count

POSITIONS = ("gk", "def", "mid", "fwd")
POSITION_LABELS = {"gk": "حارس", "def": "دفاع", "mid": "وسط", "fwd": "هجوم", "": "بدون مركز"}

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


@dataclass
class Side:
    name: str
    players: list = field(default_factory=list)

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


def _cost(a, b, level_weight, position_weight):
    gap = abs(a.total - b.total) / max(len(a.players) + len(b.players), 1)
    spread = sum(abs(a.count(pos) - b.count(pos)) for pos in POSITIONS)
    size = abs(len(a.players) - len(b.players))
    return level_weight * gap + position_weight * spread * 4 + size * 100


def balance(players, priority="level"):
    """Return (side_a, side_b, gap_percent). Sides differ in size by one at most."""
    _, level_weight, position_weight = PRIORITIES.get(priority, PRIORITIES["level"])
    a, b = Side("الفريق الأول"), Side("الفريق الثاني")
    ordered = sorted(players, key=lambda p: (p.position != "gk", -p.strength, p.key))
    half = (len(players) + 1) // 2
    for player in ordered:
        if player.position == "gk" and a.count("gk") != b.count("gk"):
            target = a if a.count("gk") < b.count("gk") else b
        else:
            target = a if (a.total <= b.total and len(a.players) < half) or len(b.players) >= half else b
        target.players.append(player)

    # Swap pairs while it helps.
    improved = True
    while improved:
        improved = False
        best = _cost(a, b, level_weight, position_weight)
        for i, j in product(range(len(a.players)), range(len(b.players))):
            a.players[i], b.players[j] = b.players[j], a.players[i]
            cost = _cost(a, b, level_weight, position_weight)
            if cost + 1e-9 < best:
                best, improved = cost, True
                break
            a.players[i], b.players[j] = b.players[j], a.players[i]

    for side in (a, b):
        side.players.sort(key=lambda p: (POSITIONS.index(p.position) if p.position in POSITIONS else 9, -p.strength))
    top = max(a.average, b.average) or 1
    gap = round(abs(a.average - b.average) / top * 100, 1)
    return a, b, gap
