"""Turn one Lichess game (export JSON) into Game + Move rows from the analyzed player's point of view."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import chess

from ..models import Game, Move
from .features import in_time_pressure, position_features
from .chessmath import (
    START_EVAL_CP,
    expected_score,
    mate_to_cp,
    opening_family,
    phase_of,
    position_key,
    win_pct,
)


class SkipGame(Exception):
    """Raised for games we deliberately don't store (variants, aborted, player not found)."""


@dataclass
class ProcessedGame:
    game: Game
    moves: list[Move]


_UNSTORED_STATUSES = {"aborted", "noStart", "unknownFinish", "created", "started"}


def _player_id(side: dict[str, Any]) -> str | None:
    user = side.get("user") or {}
    return (user.get("id") or user.get("name") or "").lower() or None


def _opponent_name(side: dict[str, Any]) -> str:
    if "aiLevel" in side:
        return f"Stockfish level {side['aiLevel']}"
    user = side.get("user") or {}
    return user.get("name") or user.get("id") or "Anonymous"


def process_lichess_game(raw: dict[str, Any], username: str, opening_exit_ply: int = 24) -> ProcessedGame:
    if raw.get("variant", "standard") != "standard" or raw.get("initialFen"):
        raise SkipGame("non-standard variant")
    if raw.get("status") in _UNSTORED_STATUSES:
        raise SkipGame(f"status {raw.get('status')}")

    players = raw.get("players", {})
    uname = username.lower()
    if _player_id(players.get("white", {})) == uname:
        color = "white"
    elif _player_id(players.get("black", {})) == uname:
        color = "black"
    else:
        raise SkipGame("player not in game")
    opp_color = "black" if color == "white" else "white"
    me, opp = players[color], players[opp_color]

    winner = raw.get("winner")
    if winner is None:
        result, score = "draw", 0.5
    elif winner == color:
        result, score = "win", 1.0
    else:
        result, score = "loss", 0.0

    sans = (raw.get("moves") or "").split()
    clocks: list[int] = raw.get("clocks") or []
    analysis: list[dict[str, Any]] = raw.get("analysis") or []

    clock_info = raw.get("clock") or {}
    initial_s = clock_info.get("initial")
    board = chess.Board()
    moves: list[Move] = []
    phase = "opening"

    for i, san in enumerate(sans):
        ply = i + 1
        mover_is_white = board.turn == chess.WHITE
        by_player = (color == "white") == mover_is_white
        fen_before = position_key(board)
        # Features of the position the player had to solve (only the analyzed player's moves).
        feats = position_features(board, phase) if by_player else None
        clock_before = clocks[i - 2] if i >= 2 and i - 2 < len(clocks) else (initial_s * 100 if initial_s else None)
        try:
            mv = board.parse_san(san)
        except ValueError as exc:  # corrupt move list: keep what we have
            raise SkipGame(f"illegal move {san} at ply {ply}") from exc
        board.push(mv)
        phase = phase_of(board, ply, phase)

        moves.append(
            Move(
                ply=ply,
                by_player=by_player,
                san=san,
                uci=mv.uci(),
                fen_before=fen_before,
                fen_after=position_key(board),
                phase=phase,
                clock_cs=clocks[i] if i < len(clocks) else None,
                structure=feats.structure if feats else None,
                tension=feats.tension if feats else None,
                forcing_moves=feats.forcing_moves if feats else None,
                time_pressure=in_time_pressure(clock_before, initial_s) if by_player else None,
            )
        )

    opening = raw.get("opening") or {}
    created_ms = raw.get("createdAt") or raw.get("lastMoveAt") or 0
    game = Game(
        source_id=raw["id"],
        url=raw.get("url") or f"https://lichess.org/{raw['id']}" + ("/black" if color == "black" else ""),
        color=color,
        result=result,
        score=score,
        expected_score=expected_score(me.get("rating"), opp.get("rating")),
        speed=raw.get("speed", "unknown"),
        rated=bool(raw.get("rated", False)),
        status=raw.get("status", "unknown"),
        played_at=datetime.fromtimestamp(created_ms / 1000, tz=UTC).replace(tzinfo=None),
        player_rating=me.get("rating"),
        opp_rating=opp.get("rating"),
        opp_name=_opponent_name(opp),
        eco=opening.get("eco"),
        opening_name=opening.get("name"),
        opening_family=opening_family(opening.get("name")),
        clock_initial_s=initial_s,
        clock_increment_s=clock_info.get("increment"),
        num_plies=len(sans),
    )
    apply_evals(game, moves, analysis, opening_exit_ply)
    return ProcessedGame(game=game, moves=moves)


def apply_evals(game: Game, moves: list[Move], analysis: list[dict[str, Any]], opening_exit_ply: int = 24) -> None:
    """Fill per-move evals, win-chance losses and the game-level summaries from engine output.

    `analysis[i]` is the eval after move i+1, White's point of view: {"eval": cp} or {"mate": n}
    (or {} when missing). Used both for Lichess's own analysis and for our Stockfish worker.
    """
    prev_eval_white = START_EVAL_CP
    exit_eval_cp: int | None = None
    player_losses: list[float] = []
    any_eval = False
    for i, m in enumerate(moves):
        eval_cp = mate = None
        entry = analysis[i] if i < len(analysis) else {}
        if "mate" in entry:
            mate = int(entry["mate"])
            eval_cp = mate_to_cp(mate)
        elif "eval" in entry:
            eval_cp = int(entry["eval"])
        m.eval_after_cp, m.mate_after = eval_cp, mate
        best = entry.get("best")
        m.best_uci = best if best and best != m.uci else None
        m.win_pct_before = m.win_pct_after = m.win_pct_loss = None
        if eval_cp is None:
            continue
        any_eval = True
        sign = 1 if m.ply % 2 == 1 else -1  # odd plies are White's moves
        m.win_pct_before = win_pct(sign * prev_eval_white)
        m.win_pct_after = win_pct(sign * eval_cp)
        m.win_pct_loss = max(0.0, m.win_pct_before - m.win_pct_after)
        prev_eval_white = eval_cp
        if m.by_player:
            player_losses.append(m.win_pct_loss)
        if m.ply == opening_exit_ply:
            exit_eval_cp = eval_cp if game.color == "white" else -eval_cp

    # Short game with evals: use the final eval as the "exit" eval.
    if exit_eval_cp is None and any_eval and moves and moves[-1].eval_after_cp is not None:
        last = moves[-1].eval_after_cp
        exit_eval_cp = last if game.color == "white" else -last
    game.has_evals = any_eval
    game.exit_eval_cp = exit_eval_cp
    game.avg_win_pct_loss = (sum(player_losses) / len(player_losses)) if player_losses else None
