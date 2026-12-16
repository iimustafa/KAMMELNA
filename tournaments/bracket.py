"""Single-elimination bracket planning: pure functions, no database writes.

The bracket is the smallest power of two that fits the teams. Teams are placed by seed using the standard
seeding order (1 meets the lowest seed, 1 and 2 can only meet in the final). With fewer teams than places the
missing seeds are byes, and since they are the highest seed numbers, each bye faces a real team: the top seeds
go straight through to the second round and no first-round game is ever empty.

Random draws shuffle the teams with a recorded number, so the organizer can preview a draw and then confirm
exactly that draw.
"""
import hashlib
import random


class BracketError(Exception):
    pass


def bracket_size_for(teams):
    size = 2
    while size < teams:
        size *= 2
    return size


def seed_order(size):
    """Seed numbers in bracket order. For 8: [1, 8, 4, 5, 2, 7, 3, 6] → games 1v8, 4v5, 2v7, 3v6."""
    if size < 2 or size & (size - 1):
        raise BracketError("حجم الجدول لازم يكون من قوى الرقم ٢.")
    order = [1, 2]
    while len(order) < size:
        total = len(order) * 2 + 1
        order = [seed for s in order for seed in (s, total - s)]
    return order


def order_entries(entries, *, seeding, seed=None):
    """Teams from first seed to last.

    random: shuffled with ``seed`` (same seed, same draw). manual: by each entry's ``seed`` number, ties and
    blanks after the numbered ones in registration order.
    """
    entries = sorted(entries, key=lambda e: e.pk)
    if seeding == "manual":
        numbered = [e for e in entries if e.seed]
        if len({e.seed for e in numbered}) != len(numbered):
            raise BracketError("فيه أكثر من فريق بنفس التصنيف. خل كل فريق برقم مختلف.")
        return sorted(numbered, key=lambda e: e.seed) + [e for e in entries if not e.seed]
    random.Random(seed).shuffle(entries)
    return entries


def plan(ordered):
    """First-round games for teams in seed order: [(slot, home, away or None for a bye), ...]."""
    if len(ordered) < 2:
        raise BracketError("تحتاج فريقين على الأقل.")
    if len({e.pk for e in ordered}) != len(ordered):
        raise BracketError("فريق مكرر في القرعة.")
    size = bracket_size_for(len(ordered))
    by_seed = {i + 1: entry for i, entry in enumerate(ordered)}
    positions = seed_order(size)
    games = []
    for slot in range(size // 2):
        home, away = by_seed.get(positions[2 * slot]), by_seed.get(positions[2 * slot + 1])
        if home is None:  # never happens with standard seeding, kept for safety
            home, away = away, None
        games.append((slot, home, away))
    return size, games


def rounds_for(size):
    count, n = 0, size
    while n > 1:
        n //= 2
        count += 1
    return count


def signature(entries):
    """Fingerprint of the teams (and seeds) a draw was made for; a confirmed draw must match the preview's."""
    raw = ",".join(f"{e.pk}:{e.seed or 0}" for e in sorted(entries, key=lambda e: e.pk))
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def new_seed():
    return random.SystemRandom().randrange(1, 10**9)
