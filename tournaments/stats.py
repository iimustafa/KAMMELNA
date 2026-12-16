"""Tournament statistics, computed from real records only.

Sources:
- Team numbers: confirmed fixtures that were actually played (byes never count). A level score decided on
  penalties counts as a win for the side that won the shootout and a loss for the other, and is also counted in
  the "penalties" column. A walkover counts as a win/loss with no goals.
- Goals, assists and cards: FixtureEvent rows the organizer entered with a confirmed result. Own goals count
  for the team that benefits, not for any player.
- Matches played: Appearance rows of confirmed fixtures.
- MVP awards: the player the organizer named man of the match in a confirmed fixture.
- Ratings: PlayerRating from the open match linked to a confirmed fixture, only for players who appeared in it.
  A player needs at least MIN_RATINGS ratings to be on the ratings leaderboard.

Ties share a rank (1, 1, 3); within a tie, players are listed by name so the order is stable.
"""
from django.db.models import Avg, Count, F, Q

from matches.models import PlayerRating

from .models import Appearance, Entry, Fixture, FixtureEvent, Tournament

MIN_RATINGS = 2
TOP = 10
DONE = Fixture.Status.COMPLETED


def _name(user):
    return user.get_full_name() or user.username


def rank(rows, key):
    """Sort rows by key (highest first) then by name, and give equal values the same rank."""
    rows = sorted(rows, key=lambda r: (-key(r), r["name"]))
    previous, current = object(), 0
    for position, row in enumerate(rows, 1):
        value = key(row)
        if value != previous:
            current, previous = position, value
        row["rank"] = current
    return rows


# ---- teams ----

def _blank(entry):
    return {"entry": entry, "team": entry.team, "name": entry.team.name, "played": 0, "won": 0, "lost": 0, "penalties": 0,
            "walkovers": 0, "gf": 0, "ga": 0, "gd": 0, "reached": 0, "out_in": None}


def team_table(tournament):
    """One row per team in the draw (or approved, before it): results, goals, stage and qualification status."""
    fixtures = list(tournament.fixtures.select_related("home__team", "away__team"))
    entries = {e.pk: e for e in tournament.approved_entries().select_related("team")}
    for f in fixtures:
        for entry in (f.home, f.away):
            if entry is not None:
                entries.setdefault(entry.pk, entry)
    rows = {pk: _blank(entry) for pk, entry in entries.items()}
    for f in fixtures:
        for entry_id in (f.home_id, f.away_id):
            if entry_id in rows:
                rows[entry_id]["reached"] = max(rows[entry_id]["reached"], f.round)
        if not f.is_played:
            continue
        for side, other in (("home", "away"), ("away", "home")):
            row = rows[getattr(f, f"{side}_id")]
            won = f.winner_id == getattr(f, f"{side}_id")
            row["played"] += 1
            row["won" if won else "lost"] += 1
            if f.walkover:
                row["walkovers"] += 1
                continue
            row["gf"] += getattr(f, f"{side}_score")
            row["ga"] += getattr(f, f"{other}_score")
            if f.home_score == f.away_score:
                row["penalties"] += 1
            if not won:
                row["out_in"] = f.round
    champion = tournament.champion_id
    for row in rows.values():
        row["gd"] = row["gf"] - row["ga"]
        if not tournament.bracket_size:
            row["status"], row["stage"] = "registered", "مسجّل"
        elif champion and row["entry"].pk == champion:
            row["status"], row["stage"] = "champion", "البطل"
        elif row["out_in"]:
            row["status"], row["stage"] = "out", f"خرج من {tournament.round_name(row['out_in'])}"
        elif tournament.status == tournament.Status.CANCELLED:
            row["status"], row["stage"] = "cancelled", "البطولة ملغية"
        else:
            row["status"], row["stage"] = "in", f"في {tournament.round_name(row['reached'] or 1)}"
    order = {"champion": 0, "in": 1, "out": 2, "registered": 3, "cancelled": 3}
    return sorted(rows.values(), key=lambda r: (order[r["status"]], -(r["out_in"] or r["reached"]), -r["won"], -r["gd"], -r["gf"], r["name"]))


# ---- players ----

def player_table(tournament):
    """Every player who appeared in a confirmed game, with their numbers in this tournament."""
    done = Q(fixture__tournament=tournament, fixture__status=DONE)
    rows = {}
    appearances = (Appearance.objects.filter(done).values("player", "entry").annotate(n=Count("pk")))
    for item in appearances:
        row = rows.setdefault(item["player"], {"player_id": item["player"], "entry_id": item["entry"], "played": 0, "goals": 0,
                                               "assists": 0, "yellow": 0, "red": 0, "mvp": 0, "rating": None, "ratings": 0})
        row["played"] += item["n"]
    if not rows:
        return []
    for item in FixtureEvent.objects.filter(done).values("player", "kind").annotate(n=Count("pk")):
        row = rows.get(item["player"])
        if row is None:
            continue
        key = {"goal": "goals", "yellow": "yellow", "red": "red"}.get(item["kind"])
        if key:
            row[key] += item["n"]
    for item in FixtureEvent.objects.filter(done, assist__isnull=False).values("assist").annotate(n=Count("pk")):
        if item["assist"] in rows:
            rows[item["assist"]]["assists"] += item["n"]
    for item in (Fixture.objects.filter(tournament=tournament, status=DONE, mvp__isnull=False).values("mvp").annotate(n=Count("pk"))):
        if item["mvp"] in rows:
            rows[item["mvp"]]["mvp"] += item["n"]
    ratings = (PlayerRating.objects.filter(match__tournament_fixture__tournament=tournament, match__tournament_fixture__status=DONE,
                                           match__tournament_fixture__appearances__player=F("rated"))
               .values("rated").annotate(avg=Avg("score"), n=Count("pk", distinct=True)))
    for item in ratings:
        if item["rated"] in rows:
            rows[item["rated"]]["rating"] = round(item["avg"], 2)
            rows[item["rated"]]["ratings"] = item["n"]
    from accounts.models import User

    users = User.objects.in_bulk(list(rows))
    entries = Entry.objects.select_related("team").in_bulk({r["entry_id"] for r in rows.values()})
    out = []
    for pk, row in rows.items():
        user = users[pk]
        row.update(user=user, name=_name(user), team=entries[row["entry_id"]].team)
        out.append(row)
    return out


def leaderboards(tournament, players=None, limit=TOP):
    players = player_table(tournament) if players is None else players
    rated = [p for p in players if p["ratings"] >= MIN_RATINGS]
    return {
        "scorers": rank([dict(p) for p in players if p["goals"]], lambda r: r["goals"])[:limit],
        "assists": rank([dict(p) for p in players if p["assists"]], lambda r: r["assists"])[:limit],
        "rated": rank([dict(p) for p in rated], lambda r: r["rating"])[:limit],
        "mvp": rank([dict(p) for p in players if p["mvp"]], lambda r: r["mvp"])[:limit],
        "cards": rank([dict(p) for p in players if p["yellow"] or p["red"]], lambda r: r["red"] * 3 + r["yellow"])[:limit],
    }


def totals(tournament):
    played = tournament.fixtures.filter(status=DONE, is_bye=False)
    scored = played.filter(walkover=False)
    goals = sum((f.home_score or 0) + (f.away_score or 0) for f in scored.only("home_score", "away_score"))
    return {
        "teams": tournament.approved_entries().count(),
        "played": played.count(),
        "left": tournament.fixtures.exclude(status=DONE).count(),
        "goals": goals,
        "average": round(goals / scored.count(), 1) if scored.exists() else None,
        "penalties": scored.filter(home_score=F("away_score")).count(),
    }


# ---- one team across tournaments ----

def team_record(team):
    """A team's record in every tournament: from confirmed, played fixtures only."""
    fixtures = (Fixture.objects.filter(status=DONE, is_bye=False).filter(Q(home__team=team) | Q(away__team=team))
                .select_related("home", "away", "winner"))
    record = {"played": 0, "won": 0, "lost": 0, "gf": 0, "ga": 0, "penalties": 0}
    for f in fixtures:
        side = "home" if f.home.team_id == team.pk else "away"
        other = "away" if side == "home" else "home"
        record["played"] += 1
        record["won" if f.winner.team_id == team.pk else "lost"] += 1
        if f.walkover:
            continue
        record["gf"] += getattr(f, f"{side}_score")
        record["ga"] += getattr(f, f"{other}_score")
        record["penalties"] += f.home_score == f.away_score
    record["gd"] = record["gf"] - record["ga"]
    record["tournaments"] = team.tournament_entries.filter(status=Entry.Status.APPROVED).values("tournament").distinct().count()
    record["titles"] = Tournament.objects.filter(champion__team=team).count()
    return record
