"""Local practice variants. A historical fit never writes to the live twin table."""
from collections import OrderedDict
from datetime import datetime, UTC
import io
import logging
import threading

import chess
import chess.engine
import numpy as np
from sqlalchemy import select

from ..models import Game, Move, TwinModel, TwinVersion
from . import twin, blunder, engine, twin_check
from .chessmath import phase_of
from .features import position_features

log = logging.getLogger(__name__)

_history = OrderedDict()
_past_lock = threading.Lock()  # fitted once, however many moves ask for it at the same time


def fit_games(session, player, games):
    """A separate twin learned only from these games (rows with id, played_at, player_rating, oldest first). Not saved."""
    moves = session.execute(select(Move.fen_before, Move.uci, Move.game_id)
        .where(Move.game_id.in_([g.id for g in games]), Move.by_player.is_(True))
        .order_by(Move.game_id, Move.ply).limit(twin.MAX_POSITIONS)).all()
    if len(games) < 2 or len(moves) < twin.MIN_POSITIONS:
        raise ValueError("A past self needs at least 200 of your moves across two games.")
    level = {g.id: g.player_rating for g in games}
    # It plays at the level of the speed the player's twin stands for, if the period has enough of it. Otherwise at the
    # average over the period's games, which weights each speed by how much of it there is.
    main = twin.main_speed(session, player)
    same = [g.player_rating for g in games if g.player_rating and g.speed == main]
    rating = int(np.median(same) if len(same) >= 10 else np.mean([g.player_rating for g in games if g.player_rating] or [1500]))
    boards = [chess.Board(m.fen_before) for m in moves]
    played = [b.parse_uci(m.uci) for b, m in zip(boards, moves)]
    data = twin._pack(boards, played, twin._forward(boards, np.array([level[m.game_id] or rating for m in moves], dtype=float)))
    rows = np.arange(len(boards))
    weights, _ = twin._fit(data, rows)
    buf = io.BytesIO()
    np.savez_compressed(buf, w=weights.astype(np.float32),
        book=np.frombuffer(twin._pack_book(twin._memory(data, rows)), dtype=np.uint8))
    return TwinModel(player_id=player.id, rating=rating, games=len(games), positions=len(rows),
        trained_at=datetime.now(UTC).replace(tzinfo=None), weights=buf.getvalue(),
        metrics={'start': str(games[0].played_at.date()), 'end': str(games[-1].played_at.date())})


def past(session, player):
    games = session.execute(select(Game.id, Game.played_at, Game.player_rating, Game.source_id, Game.speed)
        .where(Game.player_id == player.id).order_by(Game.played_at.desc(), Game.id.desc()).limit(500)).all()[::-1]
    old = games[:len(games)//2]
    key = (player.id, tuple(old))
    # Not the lock of the training: that takes minutes, and someone is waiting for this twin's first move.
    with _past_lock:
        if key not in _history:
            _history[key] = fit_games(session, player, old)
            if len(_history) > 8:
                _history.popitem(last=False)
        return _history[key]


def queen_exposure(board: chess.Board, move: chess.Move) -> bool:
    """Detect an immediate, undefended queen loss without an equivalent capture."""
    victim = board.piece_at(move.to_square)
    if victim and victim.piece_type == chess.QUEEN:
        return False
    board.push(move)
    try:
        for reply in list(board.legal_moves):
            target = board.piece_at(reply.to_square)
            if not target or target.piece_type != chess.QUEEN:
                continue
            board.push(reply)
            try:
                if not any(m.to_square == reply.to_square for m in board.legal_moves):
                    return True
            finally:
                board.pop()
        return False
    finally:
        board.pop()


def checking_moves(board):
    return [move for move in board.legal_moves if board.gives_check(move)]


def mate_in_one(board):
    for move in checking_moves(board):
        board.push(move)
        try:
            if board.is_checkmate():
                return move
        finally:
            board.pop()
    return None


def checking_mate_distance(board):
    """Find immediate mates and forced two-move mates that start with check."""
    for move in checking_moves(board):
        board.push(move)
        try:
            replies = list(board.legal_moves)
            if not replies:
                return 1
            forced = True
            for reply in replies:
                board.push(reply)
                try:
                    if mate_in_one(board) is None:
                        forced = False
                        break
                finally:
                    board.pop()
            if forced:
                return 2
        finally:
            board.pop()
    return 3


MARGIN = {"easy": 150, "normal": 65, "hard": 25}  # centipawns a move may give away
IMPROVE = ("everything", "openings", "middlegames", "endgames")  # what a future self can be better at


def engine_candidates(board, legal_options, margin=65):
    """Keep near-best moves when Stockfish is available for a short tactical search."""
    try:
        command = engine.engine_command()
    except engine.EngineUnavailable:
        return legal_options
    # The twins' own lock: waiting a moment is fine, but a move without the check is how pieces get hung, so this
    # never skips because your games are being analyzed at the same time.
    with twin_check._engine_lock:
        return _screen(command, board, legal_options, margin)


def _screen(command, board, legal_options, margin):
    try:
        with engine.open_engine(command) as stockfish:
            findings = stockfish.analyse(
                board, chess.engine.Limit(time=0.25), multipv=min(6, len(legal_options)),
                root_moves=[move for _, move in legal_options],
            )
        scores = {finding["pv"][0]: finding["score"].pov(board.turn).score(mate_score=10000)
                  for finding in findings if finding.get("pv") and finding.get("score") is not None}
        if not scores:
            return legal_options
        best = max(scores.values())
        return [item for item in legal_options if item[1] in scores and best - scores[item[1]] <= margin]
    except (chess.engine.EngineError, OSError, TimeoutError):
        log.warning("Stockfish unavailable for Twin move", exc_info=True)
        return legal_options


def version_model(session, player, version_id):
    """A saved version as a model the twin code can play."""
    v = session.get(TwinVersion, version_id)
    if v is None or v.player_id != player.id:
        raise ValueError("That version no longer exists.")
    return TwinModel(player_id=-v.id, rating=v.rating, games=v.games, positions=v.positions, trained_at=v.trained_at, weights=v.weights, metrics=v.metrics)


AIM = ("structure", "tension")
CLOSE = 1.2  # moves scoring within this of the best are all playable


def chosen_aim(session, player, focus):
    """The player's own choice of what the Anti-Twin goes for, or their statistical weak spots."""
    from .style import STRUCT_LABEL, TENSION_LABEL

    if not focus or focus == "auto":
        return weak_spots(session, player)
    if focus not in ("closed", "open", "opposite_castling", "sharp", "calm"):
        raise ValueError("Unknown aim.")
    assert focus in STRUCT_LABEL or focus in TENSION_LABEL
    return {"structure": {focus} & set(STRUCT_LABEL), "tension": {focus} & set(TENSION_LABEL)}


def improved(model, fen, focus="everything", seed=None):
    """The player's twin, playing stronger only in the part of the game that was chosen."""
    if focus not in IMPROVE:
        raise ValueError("Unknown focus.")
    board = chess.Board(fen)
    phase = phase_of(board, board.ply(), "opening")
    if focus == "everything" or focus.startswith(phase):
        return challenge(model, fen, False, seed=seed)
    return {**twin.choose(model, fen, model.rating, seed=seed), "target": model.rating}


# What each dial turns, in log-odds per step: a move with the trait becomes exp(x) times as likely as it was.
DIALS: dict[str, dict[str, float]] = {
    "attack": {"check": 0.45, "long_move": 0.2, "retreat": -0.35, "capture": 0.1},
    "trades": {"queen_trade": 0.6, "capture": 0.3},
    "pawns": {"pawn_push": 0.4},
    "caution": {"risky_square": -0.7, "early_king": -0.15, "castling": 0.4, "retreat": 0.1},
}
DIAL_STEPS = 2


def custom_model(model, dials, rating=0):
    """The player's twin with some habits turned up or down and a different level. Its opening memory stays."""
    weights = np.load(io.BytesIO(model.weights))
    w, book = twin.personal(model)[0].copy(), weights["book"]
    index = {key: i for i, (key, _) in enumerate(twin.TRAITS)}
    for dial, step in (dials or {}).items():
        if dial not in DIALS:
            raise ValueError("Unknown setting.")
        step = max(-DIAL_STEPS, min(DIAL_STEPS, int(step)))
        for trait, x in DIALS[dial].items():
            w[index[trait]] += x * step
    buf = io.BytesIO()
    np.savez_compressed(buf, w=w, book=book)
    return TwinModel(player_id=model.player_id, rating=int(min(2800, max(600, model.rating + rating))), games=model.games, positions=model.positions,
        trained_at=model.trained_at, weights=buf.getvalue(), metrics={k: v for k, v in model.metrics.items() if k not in ("speed", "speeds")})


def weak_spots(session, player):
    """The kinds of positions the statistics say this player handles worst: what an Anti-Twin steers for."""
    from .style import _verdicts

    verdicts = _verdicts(session, player)
    return {dim: {v for v, kind in verdicts.get(dim, {}).items() if kind == "weakness"} for dim in AIM}


def aim_labels(targets):
    from .style import STRUCT_LABEL, TENSION_LABEL

    return [{**STRUCT_LABEL, **TENSION_LABEL}.get(v, v) for dim in AIM for v in sorted((targets or {}).get(dim, ()))]


def _toward(f, board, us, targets):
    """How far a position is along the way to each weak kind. A single move rarely closes a center or opens a file,
    so this counts the steps that lead there (locked pawns, open files, captures in the air), not just the arrival."""
    structure, tension = targets.get("structure", ()), targets.get("tension", ())
    x = 0.0
    if "closed" in structure:
        x += 1.6 * f.locked_pawns - 1.2 * f.open_files
    if "open" in structure:
        x += 1.4 * f.open_files - 1.6 * f.locked_pawns
    if "opposite_castling" in structure:
        mine, yours = (chess.square_file(board.king(c)) for c in (us, not us))
        x += 2.5 if (mine <= 2 and yours >= 5) or (mine >= 5 and yours <= 2) else 0
    if "sharp" in tension:
        x += 0.35 * min(f.forcing_moves, 8)
    if "calm" in tension:
        x -= 0.35 * min(f.forcing_moves, 8)
    if "balanced" in tension:
        x -= 0.35 * min(abs(f.forcing_moves - 4), 6)
    return x


def _steer(board, child, targets):
    """Reward for a move that brings the player closer to one of their weak kinds of positions."""
    # Forcing moves are counted for the side to move, so compare positions with the same side to move: the player.
    before = board.copy(stack=False)
    before.turn = child.turn
    now = position_features(child, "middlegame")
    was = position_features(before, "middlegame") if before.is_valid() else now
    return _toward(now, child, board.turn, targets) - _toward(was, before, board.turn, targets)


def challenge(model, fen, anti, targets=None, seed=None, level="normal"):
    """Keep the learned style among moves that pass tactical screening. The Anti-Twin also prefers moves that lead to
    the player's weak kinds of positions (`targets`, from weak_spots) or that their likely replies handle badly.

    Good moves of about equal value are all played sometimes, so a rematch isn't the same game again."""
    board = chess.Board(fen)
    if not board.is_valid():
        raise ValueError("Invalid position")
    rating = model.rating if anti else model.rating + 200
    pred = twin.predict(model, fen, rating)
    if pred["game_over"]:
        return pred
    mate = mate_in_one(board)
    if mate is not None:
        return dict(game_over=False, move=next(
            option for option in pred["moves"] if option["uci"] == mate.uci()
        ), target=rating)
    # Establish safety against every legal move before narrowing the policy shortlist.
    options = pred["moves"]
    legal = [board.parse_uci(option["uci"]) for option in options]
    distances = []
    for move in legal:
        board.push(move)
        try:
            distances.append(checking_mate_distance(board))
        finally:
            board.pop()
    safest = max(distances)
    legal_options = [(option, move) for option, move, distance in zip(options, legal, distances)
                     if distance == safest]
    legal_options = engine_candidates(board, legal_options, MARGIN[level])
    losses = blunder.losses(board, [move for _, move in legal_options], against_best=True)
    candidates_with_cost = [(option, move, loss)
                            for (option, move), loss in zip(legal_options, losses)]
    defended = [item for item in candidates_with_cost if not queen_exposure(board, item[1])]
    viable = defended or candidates_with_cost
    minimum = min(item[2] for item in viable)
    shortlist = [item for item in viable if item[2] <= minimum + 1][:12 if anti and targets else 6]
    candidates, moves, costs = zip(*shortlist)
    scores=[]
    for option,move,cost in zip(candidates,moves,costs):
        child=board.copy()
        child.push(move)
        score=float(np.log1p(option['pct']))-4*min(20,cost)
        if child.is_checkmate():
            score=1000
        elif child.is_game_over():
            score=0
        else:
            replies=twin.predict(model,child.fen(),model.rating)['moves'][:6]
            losses=blunder.losses(child,[child.parse_uci(r['uci']) for r in replies])
            if any(child.san(m).endswith('#') for m in child.legal_moves):
                score=-1000
            elif anti:
                score+=sum(min(6,l)*(2*r['pct']-r['generic_pct'])/100
                           for l,r in zip(losses,replies))*5
            else:
                score+=min(5,min(losses))
            if anti and targets:
                score += _steer(board, child, targets)
        scores.append(score)
    scores = np.array(scores, dtype=float)
    near = np.flatnonzero(scores >= scores.max() - CLOSE * (2 if level == "easy" else 1))
    weights = np.exp((scores[near] - scores.max()) / 0.5)
    pick = near[np.random.default_rng(seed).choice(len(near), p=weights / weights.sum())]
    return dict(game_over=False, move=candidates[int(pick)], target=rating, aim=aim_labels(targets) if anti else [])


def review(model, moves, offset, black):
    """Replay legal moves and compare the user's decisions with their trained policy."""
    board = chess.Board()
    decisions = []
    for i, uci in enumerate(moves):
        if board.is_game_over():
            raise ValueError("Moves after game end")
        move = board.parse_uci(uci)
        if not move:
            raise ValueError("Null moves are not allowed")
        if i >= offset and board.turn == (chess.BLACK if black else chess.WHITE):
            decisions.append((i, board.copy(stack=False), move))
        board.push(move)
    if not decisions:
        raise ValueError("Play a move before reviewing.")
    # Rank by short capture sequences, then run the personalized model only at the critical point.
    def risk(item):
        _, b, m = item
        return blunder.losses(b, list(b.legal_moves))[list(b.legal_moves).index(m)]
    risks = [risk(item) for item in decisions]
    i, b, played = decisions[int(np.argmax(risks)) if max(risks) else -1]
    prediction = twin.predict(model, b.fen(), model.rating)
    options = prediction['moves']
    losses = blunder.losses(b, [b.parse_uci(m['uci']) for m in options])
    alternative = next((m['san'] for m, loss in zip(options, losses)
                        if loss == 0 and m['uci'] != played.uci()), None)
    return dict(ply=i+1, fen=b.fen(), played=b.san(played), predicted=options[0]['san'],
                visits=prediction['memory_visits'], alternative=alternative,
                risk=max(risks), flagged=sum(x > 0 for x in risks), decisions=len(risks))
