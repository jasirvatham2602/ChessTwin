"""Saved twins: copies of the current one, and past selves learned only from the games of a chosen period."""

from datetime import date, datetime, time, timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player, TwinModel, TwinVersion
from . import twin
from .study import _now

MAX_VERSIONS = 8
MAX_PERIOD_GAMES = 500
MIN_GAMES = 20


def _out(v: TwinVersion) -> dict:
    return {
        "id": v.id, "kind": v.kind, "name": v.name, "start": v.starts.date().isoformat(), "end": v.ends.date().isoformat(), "games": v.games,
        "positions": v.positions, "rating": v.rating, "made": v.trained_at.date().isoformat(), "same_as_now_pct": v.metrics.get("same_as_now_pct"),
    }


def _same_choices(session: Session, player: Player, model: TwinModel) -> float | None:
    """In how many recent positions this version and the current twin have the same favorite move."""
    import chess

    now = session.scalar(select(TwinModel).where(TwinModel.player_id == player.id))
    if now is None:
        return None
    fens = session.scalars(
        select(Move.fen_before).join(Game, Game.id == Move.game_id)
        .where(Game.player_id == player.id, Move.by_player.is_(True), Move.ply > 16).order_by(Game.played_at.desc(), Move.ply).limit(400)
    ).all()
    boards = [chess.Board(f) for f in fens]
    if len(boards) < 50:
        return None
    a, b = twin._distributions(boards, model, model.rating), twin._distributions(boards, now, now.rating)
    return round(100 * float(np.mean([np.argmax(x[1]) == np.argmax(y[1]) for x, y in zip(a, b, strict=True)])), 1)


def overview(session: Session, player: Player) -> dict:
    first, last, n = session.execute(select(func.min(Game.played_at), func.max(Game.played_at), func.count(Game.id)).where(Game.player_id == player.id)).one()
    rows = session.scalars(select(TwinVersion).where(TwinVersion.player_id == player.id).order_by(TwinVersion.trained_at.desc(), TwinVersion.id.desc()))
    months: dict[str, list] = {}
    main = twin.main_speed(session, player)
    for at, rating, speed in session.execute(select(Game.played_at, Game.player_rating, Game.speed).where(Game.player_id == player.id).order_by(Game.played_at)):
        months.setdefault(at.strftime("%Y-%m"), []).append(rating if main in (speed, 'all', None) else None)
    return {
        "versions": [_out(v) for v in rows], "max": MAX_VERSIONS, "min_games": MIN_GAMES, "games": n,
        "first": first.date().isoformat() if first else None, "last": last.date().isoformat() if last else None,
        "months": [{"month": m, "games": len(r), "rating": int(np.median([x for x in r if x])) if any(r) else None} for m, r in months.items()],
    }


def make(session: Session, player: Player, kind: str, name: str | None, start: date | None, end: date | None) -> dict:
    from .spar import fit_games

    count = session.scalar(select(func.count(TwinVersion.id)).where(TwinVersion.player_id == player.id))
    if count >= MAX_VERSIONS:
        raise ValueError(f"You can keep {MAX_VERSIONS} versions. Delete one first.")
    if kind == "snapshot":
        m = session.scalar(select(TwinModel).where(TwinModel.player_id == player.id))
        if m is None:
            raise ValueError("Train your twin first.")
        first, last = session.execute(select(func.min(Game.played_at), func.max(Game.played_at)).where(Game.player_id == player.id, Game.played_at <= m.trained_at)).one()
        metrics, base = {}, m.base_model
    else:
        if not start or not end or start > end:
            raise ValueError("Choose a first and a last day, in that order.")
        games = session.execute(
            select(Game.id, Game.played_at, Game.player_rating, Game.source_id, Game.speed)
            .where(Game.player_id == player.id, Game.played_at >= datetime.combine(start, time()), Game.played_at < datetime.combine(end + timedelta(days=1), time()))
            .order_by(Game.played_at.desc(), Game.id.desc()).limit(MAX_PERIOD_GAMES)
        ).all()[::-1]
        if len(games) < MIN_GAMES:
            raise ValueError(f"That period has {len(games)} games. A past self needs at least {MIN_GAMES}.")
        with twin._train_lock:
            m = fit_games(session, player, games)
        first, last, base = games[0].played_at, games[-1].played_at, twin.base_name()
        metrics = {**m.metrics, "same_as_now_pct": _same_choices(session, player, m)}
    default = f"As of {last:%b} {last.day}, {last.year}" if kind == "snapshot" else f"{first:%b %Y}" + ("" if (first.year, first.month) == (last.year, last.month) else f" to {last:%b %Y}")
    v = TwinVersion(
        player_id=player.id, kind=kind, name=(name or "").strip()[:60] or default, trained_at=m.trained_at if kind == "snapshot" else _now(), starts=first, ends=last,
        games=m.games, positions=m.positions, rating=m.rating, base_model=base, weights=m.weights, metrics={"start": str(first.date()), "end": str(last.date()), **metrics},
    )
    session.add(v)
    session.commit()
    return _out(v)


def delete(session: Session, player: Player, version_id: int) -> bool:
    v = session.get(TwinVersion, version_id)
    if v is None or v.player_id != player.id:
        return False
    session.delete(v)
    session.commit()
    return True
