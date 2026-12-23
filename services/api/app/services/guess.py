"""Guess the human: two short clips from the same position. In one the player's own moves, in the other their twin's.

The twin that plays here is a separate one, trained without the games the clips come from; otherwise its memory could
simply repeat the real moves. In the twin's clip a typical player of the opponent's rating answers. Clips have the same
length, start after the opening, and are made in advance.
"""

from __future__ import annotations

import random
import secrets

import chess
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Game, GuessAnswer, Move, Player, Share
from . import shares, twin
from .background import CannotDo
from .study import _now

ROUNDS = 5
PLIES = 16  # eight moves by each side
FIRST, LAST = 17, 45
MIN_GAMES, TRAIN, FRESH = 40, 500, 60
KEEP = 5  # sets that were never shared


def _choose(model, board: chess.Board, rating: int, rng: random.Random) -> chess.Move:
    return chess.Move.from_uci(twin.choose(model, board.fen(), rating, 1.0, rng.getrandbits(32))["move"]["uci"])


def _starts(moves: list[Move], mine: chess.Color) -> list[int]:
    """Where a clip could begin: the player to move, a real choice, a game still open, and enough moves after it."""
    out = []
    for i, m in enumerate(moves[:-PLIES]):
        if not m.by_player or not FIRST <= m.ply <= LAST or (m.win_pct_before is not None and not 15 <= m.win_pct_before <= 85):
            continue
        b = chess.Board(f"{m.fen_before} 0 1")
        if not b.is_check() and b.legal_moves.count() >= 12:
            out.append(i)
    return out


def build(session: Session, player: Player, seed: int | None = None) -> Share:
    from .spar import fit_games

    if not twin.policy_available():
        raise CannotDo("The twin network isn’t set up on this server.")
    rng = random.Random(seed if seed is not None else secrets.randbits(32))
    games = session.execute(
        select(Game.id, Game.played_at, Game.player_rating, Game.opp_rating, Game.color, Game.source_id, Game.speed).where(Game.player_id == player.id).order_by(Game.played_at.desc(), Game.id.desc()).limit(TRAIN + FRESH)
    ).all()
    if len(games) < MIN_GAMES:
        raise CannotDo(f"This needs {MIN_GAMES} of your games. You have {len(games)}.")
    n = min(FRESH, len(games) // 4)
    fresh, old = list(games[:n]), games[n:][::-1]
    try:
        with twin._train_lock:
            model = fit_games(session, player, old)
    except ValueError as exc:
        raise CannotDo("There aren’t enough of your moves to train a separate twin yet.") from exc
    rng.shuffle(fresh)
    rounds = []
    for g in fresh:
        moves = list(session.scalars(select(Move).where(Move.game_id == g.id).order_by(Move.ply)))
        spots = _starts(moves, g.color == "white")
        if not spots:
            continue
        i = rng.choice(spots)
        fen = f"{moves[i].fen_before} 0 {(moves[i].ply + 1) // 2}"
        real = [m.uci for m in moves[i : i + PLIES]]
        board, made = chess.Board(fen), []
        me = board.turn
        while len(made) < PLIES and not board.is_game_over():
            mine = board.turn == me
            m = _choose(model if mine else None, board, (g.player_rating or model.rating) if mine else (g.opp_rating or model.rating), rng)
            board.push(m)
            made.append(m.uci())
        if len(made) < PLIES or made[::2] == real[::2]:
            continue  # a clip that ends early, or the same moves, gives nothing to choose between
        rounds.append({"fen": fen, "color": g.color, "real": real, "twin": made, "human": rng.randrange(2), "game_id": g.id, "ply": moves[i].ply})
        if len(rounds) == ROUNDS:
            break
    if len(rounds) < ROUNDS:
        raise CannotDo("Your newest games don’t have enough suitable positions. Play a few more and try again.")
    for old_set in session.scalars(select(Share).where(Share.player_id == player.id, Share.kind == "guess", Share.active.is_(False)).order_by(Share.id.desc()).offset(KEEP - 1)):
        session.delete(old_set)
    row = Share(player_id=player.id, kind="guess", code=shares.new_code(shares.LINK_LEN), nickname="", active=False, created_at=_now(), data={"rounds": rounds})
    session.add(row)
    session.commit()
    return row


def questions(share: Share) -> list[dict]:
    """The rounds without their answers."""
    return [{"fen": r["fen"], "color": r["color"], "clips": [r["real"], r["twin"]] if r["human"] == 0 else [r["twin"], r["real"]]} for r in share.data["rounds"]]


def check(share: Share, number: int, pick: int) -> dict:
    """The answer to one round, for someone who has just guessed. Only the whole set of guesses is counted (`answer`)."""
    if not 0 <= number < len(share.data["rounds"]):
        raise ValueError("There is no such round.")
    human = share.data["rounds"][number]["human"]
    return {"right": pick == human, "human": human}


def record(session: Session, share_ids: list[int], by_owner: bool = False) -> dict:
    rows = dict(session.execute(select(GuessAnswer.right, func.count()).where(GuessAnswer.share_id.in_(share_ids), GuessAnswer.by_owner.is_(by_owner)).group_by(GuessAnswer.right)).all())
    return {"guesses": sum(rows.values()), "fooled": rows.get(False, 0)}


def answer(session: Session, share: Share, picks: list[int], by_owner: bool) -> dict:
    rounds = share.data["rounds"]
    if len(picks) != len(rounds):
        raise ValueError("Answer every round first.")
    first = not by_owner or not session.scalar(select(GuessAnswer.id).where(GuessAnswer.share_id == share.id, GuessAnswer.by_owner.is_(True)).limit(1))
    right = [p == r["human"] for p, r in zip(picks, rounds, strict=True)]
    if first:  # the owner's second try at the same set says nothing
        session.add_all(GuessAnswer(share_id=share.id, round=i, right=ok, by_owner=by_owner) for i, ok in enumerate(right))
        session.commit()
    return {"right": right, "human": [r["human"] for r in rounds], "fooled": right.count(False)}


def newest(session: Session, player: Player) -> Share | None:
    return session.scalar(select(Share).where(Share.player_id == player.id, Share.kind == "guess").order_by(Share.id.desc()).limit(1))


def owned(session: Session, player: Player, share_id: int) -> Share | None:
    s = session.get(Share, share_id)
    return s if s and s.kind == "guess" and s.player_id == player.id else None


def overview(session: Session, player: Player) -> dict:
    ids = list(session.scalars(select(Share.id).where(Share.player_id == player.id, Share.kind == "guess")))
    s, link = newest(session, player), shares.twin_share(session, player)
    return {
        "set": {"id": s.id, "code": s.code, "active": s.active, "nickname": s.nickname or (link.nickname if link else ""), "rounds": questions(s)} if s else None,
        "others": record(session, ids), "you": record(session, ids, True), "proof": shares.proof(session, player),
    }


def find(session: Session, code: str) -> Share | None:
    return session.scalar(select(Share).where(Share.code == shares.clean_code(code), Share.kind == "guess", Share.active.is_(True)))
