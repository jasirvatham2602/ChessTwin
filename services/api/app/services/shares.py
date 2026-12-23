"""Playing someone's twin by its link, without an account.

A share is a frozen copy: the public page is answered from it alone and never reads the player's games. The server keeps
the moves of a guest's game and plays the twin's side itself, so results are real and nobody can use the page as a free
engine for other positions. Turning a link off ends it at once, games in progress included.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
from datetime import timedelta

import chess
import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, defer

from ..config import settings
from ..models import GuestGame, Player, QuickCode, Share, TwinModel
from . import calm, chessprint, twin
from .twin_games import can_win_on_time
from .study import _now

ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # nothing that looks like something else
QUICK_LEN, LINK_LEN = 8, 12
QUICK_MINUTES = 10
MAX_PLIES = 300
KEEP_GAMES = 200  # per share, newest first
REACTIONS = ("gg", "king", "clock", "again")
CLOCK_MS, CLOCK_PLUS_MS = 5 * 60_000, 3_000  # 5+3
GRACE_MS = 1_500  # a move's trip over the network, and the pause before the twin's move is shown
SCORE_FROM = 5  # finished games before the public page shows a score
_save = threading.Lock()
_seats: threading.BoundedSemaphore | None = None


class Busy(RuntimeError):
    pass


def new_code(n: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


def clean_code(text: str) -> str:
    return "".join(c for c in text.upper() if c.isalnum())[:16]


def clean_name(text: str, fallback: str) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:24] or fallback


# ------------------------------------------------------------------------------------------ whose account it is
def proof(session: Session, player: Player) -> dict:
    """Whether this player may be shared. On a server with accounts, only by someone who can edit that player's profile."""
    if not settings.accounts:
        locked = settings.require_sign_in or settings.site_password_hash
        return {"ok": not locked, "why": "This site is behind one shared password, so guests can’t open a link to it." if locked else None}
    if player.proved_at:
        return {"ok": True}
    if player.platform == "pgn":
        return {"ok": False, "why": "Uploaded games have no public account to check, so this twin can’t be shared."}
    if not player.proof_code:
        player.proof_code = "TWIN-" + new_code(6)
        session.commit()
    lichess = player.platform == "lichess"
    return {
        "ok": False, "code": player.proof_code, "field": "Biography" if lichess else "Location",
        "where": f"https://lichess.org/account/profile" if lichess else "https://www.chess.com/settings",
        "slow": not lichess,  # Chess.com publishes profile changes at most every 12 hours
    }


def check_proof(session: Session, player: Player, client: httpx.Client | None = None) -> bool:
    """Look for the code in the player's public profile."""
    if player.proved_at or not player.proof_code or player.platform == "pgn":
        return bool(player.proved_at)
    url = f"{settings.lichess_base_url}/api/user/{player.username}" if player.platform == "lichess" else f"https://api.chess.com/pub/player/{player.username}"
    own = client or httpx.Client(timeout=15, headers={"User-Agent": settings.user_agent})
    try:
        r = own.get(url)
        r.raise_for_status()
        body = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ValueError("That site didn’t answer. Try again in a minute.") from exc
    finally:
        if client is None:
            own.close()
    fields = body.get("profile") or {} if player.platform == "lichess" else body
    if not any(player.proof_code in str(fields.get(k) or "").upper() for k in ("bio", "location", "name", "links")):
        return False
    player.proved_at = _now()
    session.commit()
    return True


# ------------------------------------------------------------------------------------------ the owner's side
def twin_share(session: Session, player: Player) -> Share | None:
    return session.scalar(select(Share).where(Share.player_id == player.id, Share.kind == "twin").options(defer(Share.weights)))


def _print(session: Session, player: Player) -> dict | None:
    r = chessprint.report(session, player) if twin.policy_available() else {"state": "unavailable"}
    if r["state"] != "ready":
        return None
    return {"archetype": r["archetype"], "visual": r["visual"], "regions": {k: {"preference": v["preference"], "evidence": v["evidence"]} for k, v in r["regions"].items()}}


def publish(session: Session, player: Player, nickname: str | None = None, refresh: bool = False) -> Share:
    """Turn the link on, making the frozen copy the first time (or again, with `refresh`)."""
    if not proof(session, player)["ok"]:
        raise ValueError("Show that this account is yours first.")
    row = twin_share(session, player)
    if row is None or refresh:
        model = session.scalar(select(TwinModel).where(TwinModel.player_id == player.id))
        if model is None:
            raise ValueError("Train your twin first.")
        if row is None:
            row = Share(player_id=player.id, kind="twin", code=new_code(LINK_LEN), nickname=clean_name(nickname or "", "A player"), created_at=_now(), data={})
            session.add(row)
        row.weights = model.weights
        row.data = {"rating": model.rating, "base_model": model.base_model, "metrics": {k: v for k, v in (model.metrics or {}).items() if k in ("speed", "safety")}, "print": _print(session, player), "made": _now().isoformat(),
                    "learned": (model.metrics or {}).get("speed_games") or model.games}
    if nickname:
        row.nickname = clean_name(nickname, row.nickname)
    row.active = True
    session.commit()
    return row


def turn_off(session: Session, player: Player) -> None:
    row = twin_share(session, player)
    if row:
        row.active = False
        session.execute(delete(QuickCode).where(QuickCode.share_id == row.id))
        session.commit()


def quick(session: Session, player: Player, adds_friend: bool) -> dict:
    row = twin_share(session, player)
    if row is None or not row.active:
        raise ValueError("Turn your link on first.")
    session.execute(delete(QuickCode).where((QuickCode.expires_at < _now()) | (QuickCode.share_id == row.id)))
    q = QuickCode(code=new_code(QUICK_LEN), share_id=row.id, expires_at=_now() + timedelta(minutes=QUICK_MINUTES), adds_friend=bool(adds_friend and settings.accounts))
    session.add(q)
    session.commit()
    return {"code": q.code, "seconds": QUICK_MINUTES * 60, "adds_friend": q.adds_friend}


def _how(g: GuestGame) -> str:
    n = (len(g.moves) + 1) // 2
    end = {"checkmate": "by checkmate", "resign": "by resignation", "timeout": "on time"}.get(g.ending or "", "")
    if g.result == "win":
        return f"{g.name} beat your twin {end} on move {n}."
    if g.result == "loss":
        return f"Your twin beat {g.name} {end} on move {n}."
    return f"{g.name} drew with your twin in {n} moves."


def game_row(g: GuestGame) -> dict:
    return {"id": g.id, "name": g.name, "friend": g.user_id is not None, "color": g.color, "result": g.result, "text": " ".join(_how(g).split()), "moves": g.moves, "at": g.moved_at.isoformat(), "seen": g.seen, "reaction": g.reaction}


def finished(session: Session, share_id: int, limit: int = 50) -> list[GuestGame]:
    return list(session.scalars(select(GuestGame).where(GuestGame.share_id == share_id, GuestGame.result.is_not(None)).order_by(GuestGame.id.desc()).limit(limit)))


def overview(session: Session, player: Player) -> dict:
    row = twin_share(session, player)
    trained = session.scalar(select(TwinModel.trained_at).where(TwinModel.player_id == player.id))
    out = {"available": twin.policy_available(), "trained": trained is not None, "proof": proof(session, player), "accounts": settings.accounts, "share": None, "games": [], "score": None}
    if row is None:
        return out
    out["share"] = {"code": row.code, "active": row.active, "nickname": row.nickname, "made": row.data.get("made"), "print": row.data.get("print"), "rating": row.data.get("rating"), "learned": row.data.get("learned"),
                    "newer": bool(trained and trained.isoformat() > (row.data.get("made") or ""))}
    out["games"] = [game_row(g) for g in finished(session, row.id)]
    out["score"] = score(session, row)
    return out


def score(session: Session, share: Share) -> dict:
    counts = dict(session.execute(select(GuestGame.result, func.count()).where(GuestGame.share_id == share.id, GuestGame.result.is_not(None)).group_by(GuestGame.result)).all())
    return {"twin": counts.get("loss", 0), "drawn": counts.get("draw", 0), "guests": counts.get("win", 0)}


def owned_game(session: Session, player: Player, game_id: int) -> GuestGame | None:
    row = twin_share(session, player)
    g = session.get(GuestGame, game_id)
    return g if row and g and g.share_id == row.id else None


def see(session: Session, player: Player) -> None:
    row = twin_share(session, player)
    if row:
        for g in session.scalars(select(GuestGame).where(GuestGame.share_id == row.id, GuestGame.result.is_not(None), GuestGame.seen.is_(False))):
            g.seen = True
        session.commit()


# ------------------------------------------------------------------------------------------ the guest's side
def find(session: Session, code: str) -> tuple[Share, QuickCode | None] | None:
    """The active twin behind a link code or an unexpired quick code."""
    code = clean_code(code)
    q = session.get(QuickCode, code) if len(code) == QUICK_LEN else None
    if q is not None:
        row = session.get(Share, q.share_id) if q.expires_at > _now() else None
    else:
        row = session.scalar(select(Share).where(Share.code == code, Share.kind == "twin"))
    return (row, q) if row and row.active else None


def public(session: Session, share: Share) -> dict:
    rating, s = share.data.get("rating"), score(session, share)
    return {"name": share.nickname, "print": share.data.get("print"), "rating": round(rating / 50) * 50 if rating else None,
            "learned": share.data.get("learned"), "score": s if sum(s.values()) >= SCORE_FROM else None}


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _board(g: GuestGame) -> chess.Board:
    b = chess.Board()
    for u in g.moves:
        b.push_uci(u)
    return b


def _end(g: GuestGame, board: chess.Board) -> None:
    o = board.outcome(claim_draw=True)
    if o is None and len(g.moves) < MAX_PLIES:
        return
    g.ending = o.termination.name.lower()[:16] if o else "too_long"
    winner = o.winner if o else None
    g.result = "draw" if winner is None else "win" if winner == (g.color == "white") else "loss"


def _spent(g: GuestGame) -> int:
    """What the guest's clock has used since the twin moved. The first move is free: nobody loses time finding the board."""
    if len(g.moves) < 2:
        return 0
    return max(0, int((_now() - g.moved_at).total_seconds() * 1000) - GRACE_MS)


def _left(g: GuestGame) -> int | None:
    if g.left_ms is None:
        return None
    return g.left_ms if g.result else max(0, g.left_ms - _spent(g))


def _flag(g: GuestGame) -> bool:
    """Ends the game if the guest's time is up. A twin that couldn't checkmate anyway only gets a draw."""
    if g.result or g.left_ms is None or _left(g) > 0:
        return False
    twins = chess.BLACK if g.color == "white" else chess.WHITE
    g.left_ms, g.ending = 0, "timeout"
    g.result = "draw" if can_win_on_time(_board(g), twins) is False else "loss"
    g.moved_at = _now()
    return True


def check_clock(session: Session, g: GuestGame) -> bool:
    """Whether the game has just ended on time."""
    with _save:
        session.refresh(g)
        over = _flag(g)
        session.commit()
    return over


def state(g: GuestGame) -> dict:
    return {"color": g.color, "moves": g.moves, "fen": _board(g).fen(), "result": g.result, "ending": g.ending, "move_number": (len(g.moves) + 1) // 2, "reaction": g.reaction,
            "left_ms": _left(g), "running": g.left_ms is not None and g.result is None and len(g.moves) >= 2}


def _reply(share: Share, g: GuestGame, moves: list[str]) -> str:
    """The twin's move, on the server's own board."""
    global _seats
    if _seats is None:
        _seats = threading.BoundedSemaphore(max(1, settings.guest_moves_at_once))
    if not _seats.acquire(timeout=3):
        raise Busy(f"{share.nickname}’s twin is thinking about someone else. Try again in a minute.")
    try:
        board = chess.Board()
        for u in moves:
            board.push_uci(u)
        model = TwinModel(player_id=-share.id, trained_at=share.created_at, weights=share.weights, metrics=share.data["metrics"], rating=share.data["rating"], base_model=share.data["base_model"])
        seed = int.from_bytes(hashlib.sha256(f"{g.token_hash}|{board.fen()}".encode()).digest()[:8])
        with calm.playing():
            return twin.choose(model, board.fen(), model.rating, 1.0, seed)["move"]["uci"]
    finally:
        _seats.release()


def begin(session: Session, share: Share, name: str, color: str, user_id: int | None, clock: bool = False) -> tuple[str, GuestGame]:
    token = secrets.token_urlsafe(24)
    g = GuestGame(share_id=share.id, token_hash=_token_hash(token), user_id=user_id, name=clean_name(name, "A guest"), color=color, moves=[], created_at=_now(), moved_at=_now(),
                  left_ms=CLOCK_MS if clock else None, increment_ms=CLOCK_PLUS_MS if clock else None)
    if color == "black":
        g.moves = [_reply(share, g, [])]
    # Games nobody came back to, and the oldest finished ones, make room.
    session.execute(delete(GuestGame).where(GuestGame.share_id == share.id, GuestGame.result.is_(None), GuestGame.moved_at < _now() - timedelta(days=2)))
    old = select(GuestGame.id).where(GuestGame.share_id == share.id).order_by(GuestGame.id.desc()).offset(KEEP_GAMES - 1)
    session.execute(delete(GuestGame).where(GuestGame.id.in_(list(session.scalars(old)))))
    session.add(g)
    session.commit()
    return token, g


def running(session: Session, token: str) -> tuple[Share, GuestGame] | None:
    g = session.scalar(select(GuestGame).where(GuestGame.token_hash == _token_hash(token)))
    share = session.get(Share, g.share_id) if g else None
    return (share, g) if share and share.active else None


def move(session: Session, share: Share, g: GuestGame, ply: int, uci: str) -> GuestGame:
    """The guest's move and the twin's answer. Sending the same move again returns the game as it stands."""
    if g.result or ply < len(g.moves):
        if g.ending == "timeout":  # the move came too late; show how it ended
            return g
        if ply < len(g.moves) and g.moves[ply] == uci:
            return g
        raise ValueError("That position has already been played.")
    board = _board(g)
    try:
        m = chess.Move.from_uci(uci)
    except ValueError:
        m = None
    if ply != len(g.moves) or board.turn != (g.color == "white") or m not in board.legal_moves:
        raise ValueError("That move isn’t possible here.")
    if check_clock(session, g) or g.result:
        return g
    left = _left(g)
    board.push(m)
    before, moves = list(g.moves), [*g.moves, uci]
    if board.outcome(claim_draw=True) is None and len(moves) < MAX_PLIES:
        try:
            answer = _reply(share, g, moves)
        except Busy:
            if left is not None:  # waiting for a free seat isn't the guest's time
                g.left_ms, g.moved_at = left, _now()
                session.commit()
            raise
        moves.append(answer)
        board.push_uci(answer)
    with _save:  # a double tap must not play two answers
        session.refresh(g)
        if g.moves != before or g.result:
            return g
        g.moves, g.moved_at = moves, _now()
        if left is not None:
            g.left_ms = left + g.increment_ms
        _end(g, board)
        session.commit()
    return g


def resign(session: Session, g: GuestGame) -> GuestGame:
    if not check_clock(session, g) and g.result is None and g.moves:
        g.left_ms = _left(g)
        g.result, g.ending, g.moved_at = "loss", "resign", _now()
        session.commit()
    return g
