from dataclasses import dataclass, field


@dataclass
class TeamLine:
    entry: object
    played: int = 0
    won: int = 0
    lost: int = 0
    scored: int = 0
    conceded: int = 0
    reached: int = 1
    stage: str = ""
    is_champion: bool = False
    is_out: bool = False

    @property
    def difference(self):
        return self.scored - self.conceded


@dataclass
class TournamentStats:
    played: int = 0
    goals: int = 0
    shootouts: int = 0
    biggest_win: object = None
    highest_scoring: object = None
    best_attack: list = field(default_factory=list)
    best_defence: list = field(default_factory=list)
    table: list = field(default_factory=list)

    @property
    def average(self):
        return round(self.goals / self.played, 1) if self.played else 0


def tournament_stats(tournament):
    entries = list(tournament.entries.select_related("team"))
    lines = {e.pk: TeamLine(entry=e) for e in entries}
    stats = TournamentStats()
    fixtures = list(tournament.fixtures.select_related("home__team", "away__team").order_by("round", "slot"))

    for f in fixtures:
        for side in (f.home_id, f.away_id):
            if side in lines:
                lines[side].reached = max(lines[side].reached, f.round)
        if not f.is_played:
            continue
        home, away = lines.get(f.home_id), lines.get(f.away_id)
        stats.played += 1
        stats.goals += f.home_score + f.away_score
        if f.went_to_penalties:
            stats.shootouts += 1
        margin = abs(f.home_score - f.away_score)
        if margin and (stats.biggest_win is None or margin > abs(stats.biggest_win.home_score - stats.biggest_win.away_score)):
            stats.biggest_win = f
        total = f.home_score + f.away_score
        if stats.highest_scoring is None or total > stats.highest_scoring.home_score + stats.highest_scoring.away_score:
            stats.highest_scoring = f
        for line, mine, theirs, side in ((home, f.home_score, f.away_score, f.home_id), (away, f.away_score, f.home_score, f.away_id)):
            if line is None:
                continue
            line.played += 1
            line.scored += mine
            line.conceded += theirs
            if f.winner_id == side:
                line.won += 1
            else:
                line.lost += 1
                line.is_out = True

    for line in lines.values():
        line.is_champion = line.entry.pk == tournament.champion_id
        if line.is_champion:
            line.stage = "البطل"
        elif tournament.bracket_size:
            line.stage = tournament.round_name(line.reached)
        else:
            line.stage = "—"

    stats.table = sorted(
        lines.values(),
        key=lambda l: (not l.is_champion, -l.reached, -l.won, -l.difference, -l.scored, l.entry.team.name),
    )
    active = [l for l in stats.table if l.played]
    if active:
        top = max(l.scored for l in active)
        stats.best_attack = [l for l in active if l.scored == top] if top else []
        fewest = min(l.conceded / l.played for l in active)
        stats.best_defence = [l for l in active if l.conceded / l.played == fewest]
    return stats
