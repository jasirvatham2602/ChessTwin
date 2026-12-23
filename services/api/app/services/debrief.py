"""The after-game debrief: one short message about a finished game, and a one-minute fix.

A decisive move is only named when there was one: the player still had a game before it and never got back to an even
position after it. "The third time" counts analyzed games of the last 30 days in which the same kind of mistake was
made (services/mistakes.py names them), this one included.
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Game, GameDebrief, Move, Player
from . import mistakes, study
from .study import _now

RECENT = 10  # games that get a debrief when the page is opened
FRESH_DAYS = 3  # older games aren't announced as new
WINDOW_DAYS = 30
OFTEN = 5  # above this, a share says more than a count
ALIVE, EVEN, WON = 40.0, 50.0, 80.0

DID = {
    "missed_mate": "missed a forced checkmate",
    "allowed_mate": "walked into a forced mate",
    "back_rank": "been caught on the back rank",
    "hung": "left a piece hanging",
    "ignored_threat": "missed that a piece was attacked",
    "bad_capture": "made a capture that loses material",
    "double_attack": "walked into a double attack",
    "in_between": "recaptured too quickly",
    "missed_material": "missed a chance to win material",
    "missed_tactic": "missed a check or a double attack",
    "trade": "made a trade that helped your opponent",
    "king_cover": "loosened the pawns in front of your king",
    "pawn_move": "pushed a pawn when a piece move was needed",
    "development": "started something before finishing development",
    "king_activity": "left your king passive in an endgame",
}
ORDINAL = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}


def move_no(ply: int) -> int:
    return (ply + 1) // 2


def turning_point(moves: list, result: str) -> tuple[Move | None, bool]:
    """The player's move to look at, and whether it decided the game."""
    mine = [m for m in moves if m.by_player and m.win_pct_loss is not None]
    costly = [m for m in mine if m.win_pct_loss >= mistakes.MISTAKE and m.best_uci]
    if not costly:
        return None, False
    worst = max(costly, key=lambda m: m.win_pct_loss)
    if result == "win":
        return worst, False
    floor = ALIVE if result == "loss" else WON
    back = EVEN if result == "loss" else WON
    final = [m for m in costly if m.win_pct_before >= floor and all(x.win_pct_before < back for x in mine if x.ply > m.ply)]
    return (max(final, key=lambda m: m.win_pct_loss), True) if final else (worst, False)


def message(game: Game, moves: list, named: dict, games_with: dict[str, int], window: int = 0) -> dict:
    """Headline, a sentence or two, and the move they are about. `window`: analyzed games in the last 30 days."""
    m, decisive = turning_point(moves, game.result)
    mine = [x for x in moves if x.by_player and x.win_pct_after is not None]
    last = mine[-1].win_pct_after if mine else None
    on_time = game.result == "loss" and game.status in ("outoftime", "timeout")
    n = move_no(m.ply) if m is not None else None
    if game.result == "win":
        title = "You won, and no single move cost you much." if m is None else f"You won. Move {n} is the one to look at."
    elif on_time and last is not None and last >= ALIVE:
        title = "You lost on time in a position that was still fine."
    elif game.result == "loss":
        title = f"You lost this at move {n}." if decisive else "No single move lost this one."
    else:
        title = f"You had this won until move {n}." if decisive else "A draw, with no single turning point."
    text = []
    key = None
    if m is not None:
        key, why = named.get((game.id, m.ply), (None, None))
        if why:
            text.append(why)
        else:
            text.append(f"{m.san} cost you {round(m.win_pct_loss)} points of win chance.")
        if m.time_pressure and m.clock_cs is not None:
            text.append(f"You had {round(m.clock_cs / 100)} seconds left.")
        count = games_with.get(key, 0)
        if key in DID and count > OFTEN:
            text.append(f"It keeps happening: in {count} of your {max(window, count)} analyzed games in the last {WINDOW_DAYS} days you’ve {DID[key]}.")
        elif key in DID and count >= 2:
            text.append(f"It’s the {ORDINAL[count]} game in the last {WINDOW_DAYS} days where you’ve {DID[key]}.")
    elif game.result != "win":
        text.append("You slipped a little at a time. None of your moves gave away more than 10 points of win chance.")
    else:
        text.append("None of your moves gave away more than 10 points of win chance. Nothing to fix here.")
    return {"title": title, "text": " ".join(text), "ply": m.ply if m is not None else None, "decisive": decisive, "concept": key, "result": game.result}


def _of_chosen_speeds(player: Player) -> list:
    """Only the speeds the player wants ChessTwin to look at."""
    return [Game.speed.in_(player.speeds)] if player.speeds else []


def _moves(session: Session, game: Game) -> list[Move]:
    return list(session.scalars(select(Move).where(Move.game_id == game.id).order_by(Move.ply)))


def ensure(session: Session, player: Player, limit: int = RECENT) -> list[GameDebrief]:
    """Write debriefs for the newest analyzed games that have none. Returns the new ones, newest game first."""
    games = list(session.scalars(
        select(Game).where(Game.player_id == player.id, Game.has_evals.is_(True), *_of_chosen_speeds(player)).order_by(Game.played_at.desc(), Game.id.desc()).limit(limit)
    ))
    have = set(session.scalars(select(GameDebrief.game_id).where(GameDebrief.game_id.in_([g.id for g in games]))))
    todo = [g for g in games if g.id not in have]
    if not todo:
        return []
    named = mistakes.named(session, player)
    dates = dict(session.execute(select(Game.id, Game.played_at).where(Game.player_id == player.id, Game.has_evals.is_(True), *_of_chosen_speeds(player))).all())
    out = []
    for g in todo:
        since = g.played_at - timedelta(days=WINDOW_DAYS)
        seen_in: dict[str, set[int]] = {}
        for (gid, _), (key, _why) in named.items():
            if gid in dates and since < dates[gid] <= g.played_at:
                seen_in.setdefault(key, set()).add(gid)
        row = GameDebrief(
            game_id=g.id, player_id=player.id, created_at=_now(), seen=g.played_at < _now() - timedelta(days=FRESH_DAYS),
            data=message(g, _moves(session, g), named, {k: len(v) for k, v in seen_in.items()}, sum(since < d <= g.played_at for d in dates.values())),
        )
        session.add(row)
        out.append(row)
    session.commit()
    return out


def _out(row: GameDebrief, game: Game) -> dict:
    return {
        "game_id": game.id, "seen": row.seen, **row.data, "move": move_no(row.data["ply"]) if row.data.get("ply") else None,
        "opponent": game.opp_name, "opp_rating": game.opp_rating, "color": game.color, "speed": game.speed, "played_at": game.played_at.isoformat(), "url": game.url,
        "opening": game.opening_family,
    }


def listing(session: Session, player: Player) -> list[dict]:
    ensure(session, player)
    rows = session.execute(
        select(GameDebrief, Game).join(Game, Game.id == GameDebrief.game_id).where(GameDebrief.player_id == player.id, *_of_chosen_speeds(player)).order_by(Game.played_at.desc(), Game.id.desc()).limit(20)
    ).all()
    return [_out(r, g) for r, g in rows]


def detail(session: Session, player: Player, game_id: int) -> dict | None:
    """The message with its fix: the position itself, then one like it from another game."""
    got = session.execute(select(GameDebrief, Game).join(Game, Game.id == GameDebrief.game_id).where(GameDebrief.player_id == player.id, Game.id == game_id)).one_or_none()
    if got is None:
        return None
    row, game = got
    fix = []
    if row.data.get("ply"):
        m = session.scalar(select(Move).where(Move.game_id == game.id, Move.ply == row.data["ply"]))
        first = study.drill_out(m, game) if m is not None and m.best_uci else None
        if first:
            fix.append(first)
            key = row.data.get("concept")
            if key:
                fix += [d for d in study.drills(session, player, "concept", key, limit=3) if d["game_id"] != game.id][:1]
    key = row.data.get("concept")
    return {**_out(row, game), "fix": fix, "advice": mistakes.CONCEPTS[key][3] if key else None, "kind": mistakes.CONCEPTS[key][1] if key else None}


def mark_seen(session: Session, player: Player, game_id: int) -> bool:
    row = session.get(GameDebrief, game_id)
    if row is None or row.player_id != player.id:
        return False
    row.seen = True
    session.commit()
    return True
