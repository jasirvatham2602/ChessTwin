"""Plain-words game search: 'games I lost with Black in the Sicilian', 'endgames where I hung a piece last month'.

A fixed list of words, not a language model: it runs anywhere, and the page shows what each search was read as and
which words it didn't use, so a misunderstanding is visible."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player
from . import mistakes
from .study import _now

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
MISTAKE_WORDS = [
    ("hung", r"hung|hang(?:ing)?|left [\w ]{0,12}en prise"), ("ignored_threat", r"missed (?:a |the )?threats?|ignored (?:a |the )?threats?"),
    ("bad_capture", r"bad captures?|lost material"), ("double_attack", r"forks?|forked|double attacks?"), ("allowed_mate", r"got mated|walked into mate|allowed mate"),
    ("missed_mate", r"missed (?:a |the )?(?:check)?mates?"), ("back_rank", r"back[- ]rank"), ("in_between", r"in-?between|zwischenzug"),
    ("overloaded", r"over(?:loaded|worked)(?: defenders?| pieces?)?"), ("weak_square", r"weak squares?|gave up (?:a |the )?squares?"), ("opposition", r"(?:missed (?:the )?)?opposition"),
    ("pawn_race", r"pawn races?"), ("passive_rook", r"passive rooks?"), ("into_pawns", r"(?:bad|wrong|worse) pawn endings?"),
    ("trade", r"bad trades?|wrong trades?"), ("king_cover", r"weakened (?:my )?king"), ("pawn_move", r"bad pawn moves?"),
]
STRUCT = {"closed": r"closed (?:centers?|centres?|positions?|games?)", "open": r"(?<!semi[- ])open (?:centers?|centres?|positions?)", "semi_open": r"semi[- ]open(?: (?:centers?|centres?|positions?))?", "opposite_castling": r"opposite[- ]?(?:side )?castl\w+"}
STRUCT_NAME = {"closed": "Closed center", "open": "Open center", "semi_open": "Semi-open center", "opposite_castling": "Opposite-side castling"}
FILLER = set("a an and any as at all by did do find for from game games get give had have i in into is it me my of on or out play played playing position positions show that the them then there these they this those to was were when where which while with won't you your against vs versus opening openings defense defence attack variation line".split())
MIN_STRUCTURE_MOVES = 8
CASTLING = {"opposite": "Castled on opposite sides", "same": "Castled on the same side", "short": "You castled short", "long": "You castled long", "none": "You never castled"}


@dataclass
class Wanted:
    result: list[str] = field(default_factory=list)
    color: str | None = None
    speeds: list[str] = field(default_factory=list)
    opening: str | None = None
    opponent: str | None = None
    structure: str | None = None
    castling: str | None = None  # a key of CASTLING
    ended: str | None = None  # the phase of the last move
    endgame: bool = False
    mistake: str | None = None
    blundered: bool = False
    material: str | None = None  # a key of MATERIAL
    opp_min: int | None = None
    opp_max: int | None = None
    stronger: bool | None = None  # opponents rated at least 100 points higher (True) or lower (False)
    time_trouble: bool = False
    slipped: bool = False
    since: datetime | None = None
    until: datetime | None = None
    max_plies: int | None = None
    min_plies: int | None = None
    labels: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)


def parse(session: Session, player: Player, text: str, now: datetime | None = None) -> Wanted:
    now = now or _now()
    w, rest = Wanted(), " " + re.sub(r"[^\w' -]", " ", text.lower().replace("’", "'")) + " "

    def take(pattern: str) -> re.Match | None:
        nonlocal rest
        m = re.search(rf"(?<![\w-])(?:{pattern})(?![\w-])", rest)
        if m:
            rest = rest[: m.start()] + " " + rest[m.end() :]
        return m

    if m := take(r"(?:against |vs |versus )?(?:players? |opponents? |someone )?(?:rated )?(over|above|at least|higher than|under|below|lower than) (\d{3,4})(?: rated)?(?: players?| opponents?)?"):
        low = m[1] in ("over", "above", "at least", "higher than")
        w.opp_min, w.opp_max = (int(m[2]), None) if low else (None, int(m[2]))
        w.labels.append(f"Opponent rated {m[2]} or {'more' if low else 'less'}")
    if m := take(r"(?:against |vs |versus )?(stronger|higher[- ]rated|weaker|lower[- ]rated) (?:players?|opponents?|opposition)"):
        w.stronger = m[1][0] in "sh"
        w.labels.append("Opponent at least 100 points " + ("stronger" if w.stronger else "weaker"))
    for key, (pattern, label, _) in MATERIAL.items():
        if take(pattern):
            w.material = key
            w.labels.append(label)
            break
    # Longer ideas first, so "threw away a winning position" isn't read as a win.
    if take(r"(?:threw|throwing|gave|giving|let|letting) (?:away |slip )?(?:a |my )?(?:winning|won|wins?)(?: positions?| games?)?(?: slip| away)?|blew [\w ]{0,14}(?:winning|won|wins?|lead)(?: positions?| games?)?|(?:was|were) winning but (?:lost|drew|didn't win)"):
        w.slipped = True
        w.labels.append("Winning position slipped")
    for key, pattern in MISTAKE_WORDS:
        if take(pattern):
            w.mistake = key
            w.labels.append(mistakes.CONCEPTS[key][1])
            break
    if take(r"time (?:trouble|pressure|scrambles?)|low on time|short of time|in zeitnot"):
        w.time_trouble = True
        w.labels.append("Mistake in time trouble")
    if take(r"blunder\w*"):
        w.blundered = True
        w.labels.append("You blundered")
    for key, pattern in STRUCT.items():
        if take(pattern):
            w.structure = key
            w.labels.append(STRUCT_NAME[key])
            break
    if take(r"end ?games?|endings?"):
        w.endgame = True
        w.labels.append("Reached an endgame")
    if take(r"as white|with white|white"):
        w.color = "white"
    elif take(r"as black|with black|black"):
        w.color = "black"
    if w.color:
        w.labels.append(f"You had {w.color.title()}")
    for name, pattern in (("win", r"won|wins?|winning|beat|victor(?:y|ies)"), ("loss", r"lost|loss(?:es)?|lose|losing|defeats?"), ("draw", r"drew|draws?|drawn")):
        if take(pattern):
            w.result.append(name)
            w.labels.append({"win": "Wins", "loss": "Losses", "draw": "Draws"}[name])
    for s in ("bullet", "blitz", "rapid", "classical"):
        if take(s):
            w.speeds.append(s)
            w.labels.append(s.title())
    if take(r"short(?: games?)?|quick(?: games?)?"):
        w.max_plies = 50
        w.labels.append("25 moves or fewer")
    elif take(r"long(?: games?)?"):
        w.min_plies = 120
        w.labels.append("60 moves or more")
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    m = take(r"(?:in |from |over )?(?:the )?(?:last|past) (\d{1,3}) (day|week|month)s?")
    if m:
        w.since = day - timedelta(days=int(m[1]) * {"day": 1, "week": 7, "month": 30}[m[2]])
        w.labels.append(f"Last {m[1]} {m[2]}s")
    elif take("today"):
        w.since = day
        w.labels.append("Today")
    elif take(r"this week|(?:the )?(?:last|past) week"):
        w.since = day - timedelta(days=7)
        w.labels.append("Last 7 days")
    elif take(r"this month"):
        w.since = day.replace(day=1)
        w.labels.append("This month")
    elif take(r"(?:the )?(?:last|past) month"):
        w.since = day - timedelta(days=30)
        w.labels.append("Last 30 days")
    elif take(r"this year"):
        w.since = day.replace(month=1, day=1)
        w.labels.append("This year")
    else:
        m = take(rf"(?:in |from )?({'|'.join(MONTHS)})(?: (20\d\d))?")
        if m:
            month = MONTHS.index(m[1]) + 1
            year = int(m[2]) if m[2] else now.year - (month > now.month)
            w.since, w.until = datetime(year, month, 1), datetime(year + month // 12, month % 12 + 1, 1)
            w.labels.append(f"{m[1].title()} {year}")
        elif m := take(r"(?:in |from )?(20\d\d)"):
            w.since, w.until = datetime(int(m[1]), 1, 1), datetime(int(m[1]) + 1, 1, 1)
            w.labels.append(m[1])
    # Whatever is left can name an opening the player has had, or an opponent.
    words = [x for x in re.findall(r"[\w'-]+", rest) if x not in FILLER]
    names = [n for n in session.scalars(select(Game.opening_name).where(Game.player_id == player.id).distinct()) if n]
    flat = {n: re.sub(r"[^\w ]", "", n.lower()) for n in names}
    for size in range(min(4, len(words)), 0, -1):
        for i in range(len(words) - size + 1):
            phrase = words[i : i + size]
            needles = [re.sub(r"[^\w]", "", re.sub(r"'s$", "s", x)) for x in phrase]
            if any(len(x) >= 4 for x in needles) and any(all(re.search(rf"\b{re.escape(x)}", f) for x in needles) for f in flat.values()):
                w.opening = " ".join(needles)
                w.labels.append(f"Opening: {' '.join(phrase).title()}")
                del words[i : i + size]
                break
        if w.opening:
            break
    for x in list(words):
        if len(x) >= 3 and session.scalar(select(Game.id).where(Game.player_id == player.id, func.lower(Game.opp_name) == x).limit(1)):
            w.opponent = x
            w.labels.append(f"Opponent: {x}")
            words.remove(x)
            break
    w.ignored = words
    return w


def _pieces(fen: str) -> tuple[dict[str, int], dict[str, int]]:
    board = fen.split(" ", 1)[0]
    return {k: board.count(k.upper()) for k in "pnbrq"}, {k: board.count(k) for k in "pnbrq"}


def _points(x: dict[str, int]) -> int:
    return x["p"] + 3 * (x["n"] + x["b"]) + 5 * x["r"] + 9 * x["q"]


def _minors(x: dict[str, int]) -> int:
    return x["n"] + x["b"]


# What is asked for, how it is shown, and the test on (the player's pieces, the opponent's).
MATERIAL = {
    "exchange_down": (r"(?:sacrificed|sacked|gave up|down|without|lost) (?:the|an) exchange|exchange sac(?:rifice)?s?", "Rook given for a minor piece", lambda a, b: a["r"] < b["r"] and _minors(a) > _minors(b) and a["q"] == b["q"]),
    "exchange_up": (r"(?:up|won) (?:the|an) exchange", "Rook won for a minor piece", lambda a, b: a["r"] > b["r"] and _minors(a) < _minors(b) and a["q"] == b["q"]),
    "queen_for": (r"queen (?:sac(?:rifice)?s?|imbalances?)|(?:gave up|sacrificed|without) (?:my |the |a )?queen|queen (?:for|against|versus|vs) (?:pieces|rooks|two rooks)", "Queen against other pieces", lambda a, b: a["q"] != b["q"] and abs(_points(a) - _points(b)) <= 5),
    "up_piece": (r"(?:up|ahead) (?:a )?(?:piece|rook|queen|material)|material up", "Ahead by a piece or more", lambda a, b: _points(a) - _points(b) >= 3),
    "down_piece": (r"(?:down|behind|minus) (?:a )?(?:piece|rook|queen|in material|material)|material down", "Behind by a piece or more", lambda a, b: _points(b) - _points(a) >= 3),
    "imbalance": (r"(?:material )?imbalances?|imbalanced|unbalanced(?: material)?", "Unequal pieces, about equal value", lambda a, b: abs(_points(a) - _points(b)) <= 2 and (a["q"], a["r"], _minors(a)) != (b["q"], b["r"], _minors(b))),
}
HELD = 6  # half-moves in a row, so a trade in progress doesn't count


def _with_material(session: Session, player: Player, key: str) -> set[int]:
    test = MATERIAL[key][2]
    found: set[int] = set()
    game, run = None, 0
    rows = session.execute(select(Move.game_id, Game.color, Move.fen_after).join(Game, Game.id == Move.game_id).where(Game.player_id == player.id).order_by(Move.game_id, Move.ply))
    for g, color, fen in rows:
        if g != game:
            game, run = g, 0
        if g in found:
            continue
        white, black = _pieces(fen)
        run = run + 1 if (test(white, black) if color == "white" else test(black, white)) else 0
        if run >= HELD:
            found.add(g)
    return found


def apply(session: Session, player: Player, q, w: Wanted):
    def has(*conditions, at_least: int = 1):
        if at_least == 1:
            return exists(select(Move.id).where(Move.game_id == Game.id, *conditions))
        return select(func.count(Move.id)).where(Move.game_id == Game.id, *conditions).scalar_subquery() >= at_least

    if w.result:
        q = q.where(Game.result.in_(w.result))
    if w.color:
        q = q.where(Game.color == w.color)
    if w.speeds:
        q = q.where(Game.speed.in_(w.speeds))
    if w.opening:
        # Names are matched word by word: "queens gambit" also finds "Queen's Gambit Declined".
        ok = [n for n in session.scalars(select(Game.opening_name).where(Game.player_id == player.id).distinct()) if n and all(re.search(rf"\b{re.escape(x)}", re.sub(r"[^\w ]", "", n.lower())) for x in w.opening.split())]
        q = q.where(Game.opening_name.in_(ok))
    if w.opponent:
        q = q.where(func.lower(Game.opp_name) == w.opponent)
    if w.opp_min:
        q = q.where(Game.opp_rating >= w.opp_min)
    if w.opp_max:
        q = q.where(Game.opp_rating <= w.opp_max)
    if w.stronger is not None:
        gap = Game.opp_rating - Game.player_rating
        q = q.where(gap >= 100 if w.stronger else gap <= -100)
    if w.structure:
        q = q.where(has(Move.by_player.is_(True), Move.structure == w.structure, at_least=MIN_STRUCTURE_MOVES if w.structure != "opposite_castling" else 4))
    if w.castling:
        def castled(me: bool, long: bool):
            side = Move.san.like("O-O-O%") if long else Move.san.like("O-O%") & ~Move.san.like("O-O-O%")
            return has(Move.by_player.is_(me), side)
        me, them = [castled(True, x) for x in (False, True)], [castled(False, x) for x in (False, True)]
        q = q.where({"opposite": or_(me[0] & them[1], me[1] & them[0]), "same": or_(me[0] & them[0], me[1] & them[1]), "short": me[0], "long": me[1], "none": ~or_(*me)}[w.castling])
    if w.ended:
        q = q.where(has(Move.ply == Game.num_plies, Move.phase == w.ended))
    if w.endgame:
        q = q.where(has(Move.phase == "endgame"))
    if w.blundered:
        q = q.where(has(Move.by_player.is_(True), Move.win_pct_loss >= 15))
    if w.time_trouble:
        q = q.where(has(Move.by_player.is_(True), Move.time_pressure.is_(True), Move.win_pct_loss >= mistakes.MISTAKE))
    if w.slipped:
        q = q.where(Game.result != "win", has(Move.by_player.is_(True), Move.win_pct_before >= mistakes.WON))
    if w.material:
        q = q.where(Game.id.in_(_with_material(session, player, w.material)))
    if w.mistake:
        ids = {g for (g, _), (key, _) in mistakes.named(session, player).items() if key == w.mistake}
        q = q.where(Game.id.in_(ids))
    if w.since:
        q = q.where(Game.played_at >= w.since)
    if w.until:
        q = q.where(Game.played_at < w.until)
    if w.max_plies:
        q = q.where(or_(Game.num_plies <= w.max_plies))
    if w.min_plies:
        q = q.where(Game.num_plies >= w.min_plies)
    return q
