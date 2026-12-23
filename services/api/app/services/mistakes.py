"""The mistake library: every costly move, sorted by the chess idea behind it.

Each mistake is named from what is stored with the game: the position, the move played, the engine's better move,
and the engine's answer to the mistake. The rules look at one thing at a time (does the answer win a piece? was that
piece already attacked? is the better move a check?) and the first one that fits names the mistake, so each has
exactly one name. The rules are written by hand: a name describes what can be seen on the board, not what the
player was thinking.

How often a player makes each kind is compared with their opponents in the same games, found the same way.
"""

from collections import defaultdict
from functools import lru_cache

import chess
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DrillAttempt, Game, Move, Player
from . import calm
from .blunder import VALUE, material, qsearch
from .insights import _bh

MISTAKE = 10.0  # win-chance points given away
MIN_GAMES = 20
MIN_COUNT = 12  # of one kind, both players together, before comparing
BOOT = 1000
WON = 80.0  # win chance that counts as a winning position

# key: (group, title, what it is, what to do about it)
CONCEPTS: dict[str, tuple[str, str, str, str]] = {
    "missed_mate": ("Tactical", "Missed checkmates", "You had a forced mate and played something else.", "With the enemy king exposed, go through every check before any other move."),
    "allowed_mate": ("Tactical", "Walking into mate", "Your move let the opponent force checkmate.", "Before you move, look at every check your opponent would have next."),
    "back_rank": ("Tactical", "Back-rank trouble", "Your king had no way off the back rank and a rook or queen got in.", "Give the king an escape square before the heavy pieces come off their posts."),
    "hung": ("Tactical", "Pieces left hanging", "Your move left a piece where it could be taken for too little.", "Before letting go of the piece, ask what can capture on the square and what the move stops defending."),
    "overloaded": ("Tactical", "Overworked defenders", "One of your pieces had to guard two things, and the opponent used it.", "When a piece guards something, ask what else it already has to guard."),
    "ignored_threat": ("Tactical", "Threats you didn’t answer", "A piece was already attacked and your move didn’t deal with it.", "After each opponent move, ask what it attacks before you look for your own ideas."),
    "bad_capture": ("Tactical", "Captures that lose material", "You took something, and the recaptures cost you more.", "Count attackers and defenders to the end of the exchange before you start it."),
    "double_attack": ("Tactical", "Walking into double attacks", "Your move let one enemy piece attack two things at once.", "Check knight and queen moves that hit two of your loose pieces or your king."),
    "in_between": ("Tactical", "Missed in-between moves", "You recaptured right away, but a forcing move first was stronger.", "Before recapturing, check whether a check or a bigger capture comes first."),
    "missed_material": ("Tactical", "Material you could have won", "A capture or promotion would have won material and you played something else.", "Scan for undefended enemy pieces on every move."),
    "missed_tactic": ("Tactical", "Missed checks and double attacks", "The better move was a check or hit two things at once.", "Look at checks, captures and double threats before quiet moves."),
    "trade": ("Positional", "Trades that help the opponent", "You exchanged pieces evenly, but keeping them was better.", "Before a trade, compare the two pieces: is yours the better one?"),
    "king_cover": ("Positional", "Loosening your king", "You pushed a pawn in front of your own king and it cost you.", "Leave the pawns by your king alone unless the push solves a concrete problem."),
    "weak_square": ("Positional", "Giving up a square", "Your pawn move left a square no pawn can cover again, and an enemy piece went there.", "Before a pawn steps forward, look at the squares beside it that it stops guarding."),
    "pawn_move": ("Positional", "Pawn moves at the wrong moment", "You pushed a pawn when a piece move was needed. Pawns can’t go back.", "Ask which of your pieces is doing the least, and move that one first."),
    "placement": ("Positional", "Quiet moves that lose ground", "Nothing was lost at once, but another move was clearly better. This is the group for whatever the others don’t explain.", "Compare two candidate moves before you choose one."),
    "development": ("Strategic", "Acting before development", "In the opening you did something else when developing or castling was better.", "Get the minor pieces out and castle before starting anything."),
    "into_pawns": ("Endgame", "Trading into a worse pawn ending", "You traded the last pieces, and the pawn ending was the wrong one.", "Before the last trade, count the pawn ending that comes out of it."),
    "opposition": ("Endgame", "Missing the opposition", "Your king could have faced the enemy king with the other side to move.", "In pawn endings, look first for the square that leaves one square between the kings."),
    "pawn_race": ("Endgame", "Misjudged pawn races", "Both sides had a passed pawn and you chose wrongly between running and something else.", "Count the moves to queen for both sides before you touch anything."),
    "passive_rook": ("Endgame", "Passive rooks", "Your rook had a much more active square and you didn't use it.", "In rook endings, activity is worth more than a pawn. Put the rook behind passed pawns."),
    "king_activity": ("Endgame", "A passive king in the endgame", "The king move was the strong one and you played something else.", "With queens off, bring the king toward the center and the pawns."),
    "endgame": ("Endgame", "Endgame technique", "Other endgame moves that cost you part of the result.", "Play these out against the engine: winning them once teaches more than reading."),
}
CATCH_ALL = ("placement", "endgame")
GROUPS = ("Tactical", "Positional", "Strategic", "Endgame")
NAMES = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}


def _forks(board: chess.Board, sq: int) -> bool:
    """The piece on `sq` attacks two worthwhile targets and can't simply be taken."""
    piece = board.piece_at(sq)
    if piece is None:
        return False
    them = not piece.color
    if board.attackers(them, sq) and (VALUE[piece.piece_type] > 1 or not board.attackers(piece.color, sq)):
        cheapest = min(VALUE[board.piece_type_at(s)] or 10 for s in board.attackers(them, sq))
        if cheapest <= VALUE[piece.piece_type] or not board.attackers(piece.color, sq):
            return False
    targets = 0
    for s in board.attacks(sq):
        t = board.piece_at(s)
        if t and t.color == them:
            loose = not board.attackers(them, s)
            if t.piece_type == chess.KING or VALUE[t.piece_type] > VALUE[piece.piece_type] or (loose and VALUE[t.piece_type] >= 3):
                targets += 1
    return targets >= 2


def _after(board: chess.Board, move: chess.Move) -> int:
    """Our material balance after `move` and the opponent's best captures."""
    board.push(move)
    v = -qsearch(board)
    board.pop()
    return v


def _swing(n: int) -> str:
    return {1: "a pawn", 2: "two pawns’ worth", 3: "a minor piece’s worth", 5: "a rook’s worth", 9: "a queen’s worth"}.get(n, f"{n} pawns’ worth")


def _overloaded(after: chess.Board, rm: chess.Move, us: chess.Color) -> tuple[int, int] | None:
    """The one piece that can take back on the square of `rm`, and the other piece it then stops defending."""
    b = after.copy(stack=False)
    b.push(rm)
    takers = {m.from_square for m in b.legal_moves if m.to_square == rm.to_square}
    if len(takers) != 1 or b.is_check():
        return None
    d = takers.pop()
    guarded = [s for s in after.attacks(d) if s != rm.to_square and (p := after.piece_at(s)) and p.color == us and VALUE[p.piece_type] >= 3
               and after.attackers(us, s) == chess.SquareSet([d]) and after.attackers(not us, s)]
    if not guarded:
        return None
    b.push(next(m for m in b.legal_moves if m.from_square == d and m.to_square == rm.to_square))
    for s in guarded:
        if not b.attackers(us, s) and any(m.to_square == s for m in b.legal_moves):
            return d, s
    return None


def _only_pawns(board: chess.Board) -> bool:
    return board.occupied == board.kings | board.pawns


def _passed(board: chess.Board, color: chess.Color) -> chess.SquareSet:
    out = chess.SquareSet()
    for s in board.pieces(chess.PAWN, color):
        f, r = chess.square_file(s), chess.square_rank(s)
        if not any(abs(chess.square_file(t) - f) <= 1 and ((chess.square_rank(t) > r) if color else (chess.square_rank(t) < r)) for t in board.pieces(chess.PAWN, not color)):
            out.add(s)
    return out


def _gives_up(b: chess.Board, after: chess.Board, pm: chess.Move, sq: int, us: chess.Color) -> bool:
    """The pawn move `pm` was the last chance to ever guard `sq`, on our side of the board."""
    def can_guard(s: int) -> bool:
        ahead = (chess.square_rank(sq) - chess.square_rank(s)) * (1 if us else -1)
        return abs(chess.square_file(s) - chess.square_file(sq)) == 1 and ahead >= 1
    rank = chess.square_rank(sq) if us else 7 - chess.square_rank(sq)
    return 2 <= rank <= 4 and can_guard(pm.from_square) and not any(can_guard(s) for s in after.pieces(chess.PAWN, us))


def _rook_reach(board: chess.Board, sq: int, us: chess.Color) -> int:
    return sum(1 for s in board.attacks(sq) if not (p := board.piece_at(s)) or p.color != us)


def _behind_passer(board: chess.Board, sq: int) -> bool:
    for c in chess.COLORS:
        for p in _passed(board, c):
            if chess.square_file(p) == chess.square_file(sq) and (chess.square_rank(sq) < chess.square_rank(p)) == c and not chess.SquareSet.between(sq, p) & board.occupied:
                return True
    return False


@lru_cache(maxsize=60_000)
def classify(fen: str, played: str, best: str, reply: str | None, last: str | None, phase: str, had_mate: bool, gets_mated: bool) -> tuple[str, str]:
    """The idea behind one mistake, and a sentence about it. `reply` is the engine's answer, `last` the move before."""
    b = chess.Board(f"{fen} 0 1")
    us = b.turn
    pm, bm = chess.Move.from_uci(played), chess.Move.from_uci(best)
    psan, bsan = b.san(pm), b.san(bm)
    piece, better = b.piece_type_at(pm.from_square), b.piece_type_at(bm.from_square)
    now = material(b)
    took = b.is_capture(pm)
    after = b.copy(stack=False)
    after.push(pm)
    rm = chess.Move.from_uci(reply) if reply else None
    if rm is not None and rm not in after.legal_moves:
        rm = None
    rsan = after.san(rm) if rm else None

    if had_mate and not gets_mated:
        return "missed_mate", f"{bsan} kept a forced mate. After {psan} it was gone."
    if not gets_mated and rm:
        after.push(rm)
        gets_mated = after.is_checkmate()
        after.pop()
    if gets_mated:
        king = after.king(us)
        home = chess.square_rank(king) == (0 if us == chess.WHITE else 7)
        if rm and home and after.piece_type_at(rm.from_square) in (chess.ROOK, chess.QUEEN) and chess.square_rank(rm.to_square) == chess.square_rank(king):
            return "back_rank", f"After {psan}, {rsan} breaks in on the back rank and it’s mate by force. {bsan} was the move."
        return "allowed_mate", f"{psan} allows a forced mate{f' starting with {rsan}' if rsan else ''}. {bsan} held on."
    if rm:
        hit = after.piece_at(rm.to_square)
        after.push(rm)
        lost = now - qsearch(after, depth=4)  # it's our turn again: what's left after the best captures
        fork = _forks(after, rm.to_square)
        after.pop()
        if hit and lost >= 2 and rm.to_square != pm.to_square and (jobs := _overloaded(after, rm, us)):
            d, other = jobs
            return "overloaded", f"After {psan}, {rsan} works because your {NAMES[after.piece_type_at(d)]} on {chess.square_name(d)} can't take back and keep guarding the {NAMES[after.piece_type_at(other)]} on {chess.square_name(other)}. {bsan} was better."
        if hit and hit.piece_type != chess.PAWN and lost >= 2:
            name = NAMES[hit.piece_type]
            if rm.to_square == pm.to_square:
                if took:
                    return "bad_capture", f"{psan} looks like a capture, but {rsan} takes back and you end up {_swing(lost)} down. {bsan} was better."
                return "hung", f"{psan} puts the {name} where {rsan} takes it. {bsan} was better."
            # Could they have taken it just as well before this move?
            threat = b.copy(stack=False)
            threat.push(chess.Move.null())
            if not b.is_check() and any(m.to_square == rm.to_square and _after(threat, m) >= 2 - now for m in threat.legal_moves):
                return "ignored_threat", f"The {name} on {chess.square_name(rm.to_square)} was already attacked. After {psan}, {rsan} takes it. {bsan} dealt with it."
            return "hung", f"{psan} leaves the {name} on {chess.square_name(rm.to_square)} to {rsan}. {bsan} was better."
        if fork:
            return "double_attack", f"After {psan}, {rsan} attacks two things at once. {bsan} avoided it."
    best_board = b.copy(stack=False)
    best_board.push(bm)
    if _only_pawns(b):
        mine, theirs = best_board.king(us), best_board.king(not us)
        df, dr = abs(chess.square_file(mine) - chess.square_file(theirs)), abs(chess.square_rank(mine) - chess.square_rank(theirs))
        if better == chess.KING and {df, dr} == {0, 2}:
            return "opposition", f"{bsan} takes the opposition: the kings face each other and the other side has to give way. {psan} let it go."
        ours = _passed(b, us)
        if ours and _passed(b, not us) and (pm.from_square in ours) != (bm.from_square in ours):
            run, wait = (bsan, psan) if bm.from_square in ours else (psan, bsan)
            return "pawn_race", f"Both sides have a passed pawn. {'Running with ' + run + ' was in time, ' + wait + ' was not' if run == bsan else 'Running with ' + run + ' was too early, ' + wait + ' came first'}."
    else:
        end = after.copy(stack=False)
        if rm and not _only_pawns(end) and rm.to_square == pm.to_square:
            end.push(rm)
        if _only_pawns(end) and not _only_pawns(best_board) and took:
            return "into_pawns", f"{psan} trades into a pawn ending that goes wrong. {bsan} kept the pieces on."
    if last and took and pm.to_square == chess.Move.from_uci(last).to_square and bm.to_square != pm.to_square and (b.is_capture(bm) or b.gives_check(bm)):
        return "in_between", f"Recapturing with {psan} was natural, but {bsan} first was stronger."
    won = _after(b, bm) - now
    if won >= 2 and (b.is_capture(bm) or bm.promotion) and won > _after(b, pm) - now:
        return "missed_material", f"{bsan} wins {_swing(won)}. You played {psan}."
    if best_board.is_check() or _forks(best_board, bm.to_square):
        return "missed_tactic", f"{bsan} {'gives check' if best_board.is_check() else 'attacks two things at once'} and was much stronger than {psan}."
    if took and piece != chess.PAWN and rm and rm.to_square == pm.to_square:
        return "trade", f"{psan} {rsan} is an even trade, but {bsan} was better."
    if phase == "opening":
        home = {chess.WHITE: 0, chess.BLACK: 7}[us]
        develops = b.is_castling(bm) or (better in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(bm.from_square) == home)
        did = b.is_castling(pm) or (piece in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(pm.from_square) == home)
        if develops and not did:
            return "development", f"{bsan} {'gets the king safe' if b.is_castling(bm) else 'develops a piece'}. {psan} could wait."
    if piece == chess.PAWN and phase != "endgame" and not took and rm and after.piece_type_at(rm.from_square) != chess.PAWN and _gives_up(b, after, pm, rm.to_square, us):
        return "weak_square", f"After {psan}, no pawn can guard {chess.square_name(rm.to_square)} any more, and {rsan} goes there. {bsan} was better."
    if piece == chess.PAWN and phase != "endgame":
        king = b.king(us)
        if not took and chess.square_file(king) not in (3, 4) and abs(chess.square_file(king) - chess.square_file(pm.from_square)) <= 1:
            return "king_cover", f"{psan} moves a pawn away from your own king. {bsan} was better."
        if better != chess.PAWN:
            return "pawn_move", f"{psan} commits a pawn when the {NAMES[better]} move {bsan} was needed."
    if phase == "endgame":
        if better == chess.ROOK and not b.knights | b.bishops | b.queens and b.pieces(chess.ROOK, not us):
            stayed = pm.to_square if pm.from_square == bm.from_square else bm.from_square
            if stayed == pm.to_square or after.piece_type_at(stayed) == chess.ROOK:
                behind = _behind_passer(best_board, bm.to_square) and not _behind_passer(after, stayed)
                if behind or _rook_reach(best_board, bm.to_square, us) - _rook_reach(after if stayed == pm.to_square else b, stayed, us) >= 3:
                    return "passive_rook", f"{bsan} {f'puts the rook behind the passed pawn. {psan} didn’t' if behind else f'makes the rook active. {psan} left it passive'}."
        if better == chess.KING and piece != chess.KING:
            return "king_activity", f"{bsan} uses the king. {psan} left it out of play."
        return "endgame", f"{bsan} was the way to play this ending, not {psan}."
    return "placement", f"{bsan} was clearly better than {psan}{f', which runs into {rsan}' if rsan else ''}."


def describe(fen: str, played: str, best: str, reply: str | None = None, last: str | None = None, phase: str = "middlegame", had_mate: bool = False, gets_mated: bool = False) -> dict:
    key, text = classify(" ".join(fen.split()[:4]), played, best, reply, last, phase, had_mate, gets_mated)
    return {"key": key, "title": CONCEPTS[key][1], "text": text}


def _read(rows: list) -> tuple[list[dict], dict[int, dict[bool, int]], dict[int, dict[bool, list[int]]]]:
    """Every mistake with its name; analyzed moves per game and side; winning positions [reached, let slip]."""
    found: list[dict] = []
    moves: dict[int, dict[bool, int]] = defaultdict(lambda: {True: 0, False: 0})
    won: dict[int, dict[bool, list[int]]] = defaultdict(lambda: {True: [0, 0], False: [0, 0]})
    games: dict[int, list] = defaultdict(list)
    for m in rows:
        games[m.game_id].append(m)
    for n, (gid, ms) in enumerate(games.items()):
        if n % 10 == 9:
            calm.wait(0.5)
        for i, m in enumerate(ms):
            if m.win_pct_loss is None:
                continue
            moves[gid][m.by_player] += 1
            if m.win_pct_before >= WON:
                won[gid][m.by_player][0] = 1
            if m.win_pct_loss < MISTAKE or not m.best_uci:
                continue
            if m.win_pct_before >= WON and m.win_pct_after < 60:
                won[gid][m.by_player][1] = 1
            side = 1 if m.ply % 2 else -1
            prev = ms[i - 1] if i and ms[i - 1].ply == m.ply - 1 else None
            nxt = ms[i + 1] if i + 1 < len(ms) and ms[i + 1].ply == m.ply + 1 else None
            reply = (nxt.best_uci or nxt.uci) if nxt is not None else None
            had = bool(prev is not None and prev.mate_after and prev.mate_after * side > 0)
            mated = bool(m.mate_after and m.mate_after * side < 0)
            try:
                key, text = classify(m.fen_before, m.uci, m.best_uci, reply, prev.uci if prev is not None else None, m.phase, had, mated)
            except (ValueError, AssertionError):
                continue  # a stored move that doesn't fit its position
            found.append({"game_id": gid, "ply": m.ply, "mine": m.by_player, "key": key, "text": text, "loss": m.win_pct_loss, "san": m.san})
    return found, moves, won


_FIELDS = (Move.game_id, Move.ply, Move.by_player, Move.san, Move.uci, Move.fen_before, Move.phase, Move.best_uci, Move.mate_after, Move.win_pct_before, Move.win_pct_after, Move.win_pct_loss)


def _rows(session: Session, player: Player, game_id: int | None = None) -> list:
    q = select(*_FIELDS).join(Game, Move.game_id == Game.id).where(Game.player_id == player.id, Game.has_evals.is_(True))
    if game_id is not None:
        q = q.where(Game.id == game_id)
    return list(session.execute(q.order_by(Move.game_id, Move.ply)))


def named(session: Session, player: Player) -> dict[tuple[int, int], tuple[str, str]]:
    """(game, ply) -> (concept, sentence) for the player's own mistakes."""
    return {(x["game_id"], x["ply"]): (x["key"], x["text"]) for x in _read(_rows(session, player))[0] if x["mine"]}


def explain(session: Session, player: Player, game_id: int, ply: int) -> dict | None:
    """The name of one move's mistake, or None if it wasn't one."""
    for x in _read(_rows(session, player, game_id))[0]:
        if x["ply"] == ply:
            return {"key": x["key"], "title": CONCEPTS[x["key"]][1], "text": x["text"], "advice": CONCEPTS[x["key"]][3]}
    return None


def _compare(a: np.ndarray, na: np.ndarray, b: np.ndarray, nb: np.ndarray, weights: np.ndarray) -> tuple[float, float, float]:
    """Rates per 100 of both sides and the bootstrap p-value of their difference; games are resampled whole."""
    mine, theirs = 100 * a.sum() / max(na.sum(), 1), 100 * b.sum() / max(nb.sum(), 1)
    diff = weights @ a / np.maximum(weights @ na, 1) - weights @ b / np.maximum(weights @ nb, 1)
    p = 2 * min((np.sum(diff <= 0) + 1) / (BOOT + 1), (np.sum(diff >= 0) + 1) / (BOOT + 1))
    return float(mine), float(theirs), min(1.0, float(p))


def library(session: Session, player: Player) -> dict:
    found, moves, won = _read(_rows(session, player))
    order = list(session.scalars(select(Game.id).where(Game.player_id == player.id, Game.has_evals.is_(True)).order_by(Game.played_at, Game.id)))
    order = [g for g in order if g in moves]
    n = len(order)
    out: dict = {"games": n, "moves": sum(v[True] for v in moves.values()), "mistakes": sum(x["mine"] for x in found), "concepts": [], "groups": list(GROUPS), "winning": None}
    if not n:
        return out
    at = {g: i for i, g in enumerate(order)}
    info = {g.id: g for g in session.scalars(select(Game).where(Game.id.in_({x["game_id"] for x in found if x["mine"]})))}
    tried: dict[tuple[int, int], int] = {}
    for a in session.scalars(select(DrillAttempt).where(DrillAttempt.player_id == player.id).order_by(DrillAttempt.attempted_at, DrillAttempt.id)):
        tried[(a.game_id, a.ply)] = tried.get((a.game_id, a.ply), 0) + 1 if a.correct else 0
    nm = np.array([moves[g][True] for g in order], float)
    nt = np.array([moves[g][False] for g in order], float)
    weights = np.random.default_rng(0).multinomial(n, np.full(n, 1 / n), size=BOOT).astype(float)
    counts = {k: np.zeros((2, n)) for k in CONCEPTS}
    for x in found:
        counts[x["key"]][0 if x["mine"] else 1, at[x["game_id"]]] += 1
    half = n // 2
    tests: list[tuple[dict, float]] = []
    for key, (group, title, what, advice) in CONCEPTS.items():
        mine = [x for x in found if x["mine"] and x["key"] == key]
        if not mine:
            continue
        c = counts[key]
        rate, theirs, p = _compare(c[0], nm, c[1], nt, weights)
        mine.sort(key=lambda x: (-at[x["game_id"]] // 25, -x["loss"]))  # recent ones first, the costliest of those first
        examples, seen = [], set()
        for x in mine:
            if x["game_id"] in seen:
                continue
            seen.add(x["game_id"])
            g = info[x["game_id"]]
            examples.append({"game_id": g.id, "ply": x["ply"], "san": x["san"], "text": x["text"], "loss": round(x["loss"], 1), "opponent": g.opp_name, "date": g.played_at.date().isoformat()})
            if len(examples) == 3:
                break
        practiced = [tried[k] for k in ((x["game_id"], x["ply"]) for x in mine) if k in tried]
        row = {
            "key": key, "group": group, "title": title, "what": what, "advice": advice, "count": len(mine), "games": len({x["game_id"] for x in mine}),
            "avg_loss": round(sum(x["loss"] for x in mine) / len(mine), 1), "rate": round(rate, 2), "opponents": round(theirs, 2),
            "older": round(100 * c[0, :half].sum() / max(nm[:half].sum(), 1), 2), "newer": round(100 * c[0, half:].sum() / max(nm[half:].sum(), 1), 2),
            "verdict": "unclear", "practiced": len(practiced), "solved": sum(v > 0 for v in practiced), "examples": examples,
        }
        out["concepts"].append(row)
        if n >= MIN_GAMES and c.sum() >= MIN_COUNT:
            tests.append((row, p))
    for (row, _), q in zip(tests, _bh([p for _, p in tests]), strict=True):
        if q <= 0.1:
            row["verdict"] = "more" if row["rate"] > row["opponents"] else "less"
    # What sets the player apart comes first, then what costs the most; the two catch-all groups come after the ones that say something.
    out["concepts"].sort(key=lambda r: (r["verdict"] != "more", r["key"] in CATCH_ALL, -r["count"] * r["avg_loss"]))
    w = np.array([[*won[g][True], *won[g][False]] for g in order], float)
    if w[:, 0].sum() >= MIN_COUNT:
        mine, theirs, p = _compare(w[:, 1], w[:, 0], w[:, 3], w[:, 2], weights)
        out["winning"] = {"reached": int(w[:, 0].sum()), "slipped": int(w[:, 1].sum()), "rate": round(mine, 1), "opponents": round(theirs, 1),
                          "verdict": ("more" if mine > theirs else "less") if p <= 0.05 and n >= MIN_GAMES else "unclear"}
    return out
