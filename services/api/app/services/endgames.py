"""The endgame trainer: classic positions every player should know, and endgames from the player's own games that
should have gone better. The player makes the moves; the engine defends (or presses) as well as it can.

Tablebases are the judge where they reach (tablebase.py: up to 7 pieces), and the engine elsewhere: after each move
they check that the win (or the draw) is still there. The engine picks the answer, among moves that give nothing away."""

from collections.abc import Sequence
from datetime import timedelta

import chess
import chess.engine
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import EndgameAttempt, Game, Move, Player
from . import look, mistakes, tablebase
from .engine import open_engine
from .study import _now

TIME_S = 0.5
HELD = 15  # moves without a slip: the draw counts as held
LOST_WIN, LOST_DRAW = 120, -150  # centipawns for the player: below this the result has slipped
MAX_OWN = 12
MAX_MEN = 16

# key: (group, title, goal, fen, what to know). Checked with tablebases up to 4 pieces and with a deep search above.
LESSONS: dict[str, tuple[str, str, str, str, str]] = {
    "two-rooks": ("Checkmates", "Two rooks", "win", "8/8/8/4k3/8/8/8/R3K2R w - - 0 1", "One rook holds a rank, the other checks from the next one. If the king comes close, slide the rook to the far side."),
    "queen": ("Checkmates", "King and queen", "win", "8/8/8/4k3/8/8/8/4K2Q w - - 0 1", "Use the queen to shrink the box around the king, then bring your own king. Watch out for stalemate at the edge."),
    "rook": ("Checkmates", "King and rook", "win", "8/8/8/4k3/8/8/8/4K2R w - - 0 1", "The rook cuts the king off, your king walks up to face it, and a rook check then pushes it one row back."),
    "two-bishops": ("Checkmates", "Two bishops", "win", "8/8/8/4k3/8/8/8/2B1KB2 w - - 0 1", "Side by side, the bishops build a wall the king can't cross. Bring your king up, then push the king into a corner."),
    "bishop-knight": ("Checkmates", "Bishop and knight", "win", "8/8/8/4k3/8/8/8/2B1K1N1 w - - 0 1", "The hardest of the basic mates. Force the king to the edge, then along it to a corner of your bishop's color. You have fifty moves."),
    "key-squares": ("Pawn endings", "The king goes first", "win", "4k3/8/4K3/4P3/8/8/8/8 w - - 0 1", "With your king on the sixth rank in front of the pawn, you win. Move the king, not the pawn."),
    "spare-tempo": ("Pawn endings", "Save the pawn move", "win", "8/8/4k3/8/4K3/8/4P3/8 w - - 0 1", "The kings face each other. A quiet pawn move passes the turn, and the other king has to give way."),
    "opposition": ("Pawn endings", "Hold with the opposition", "draw", "4k3/8/4P3/4K3/8/8/8/8 b - - 0 1", "When you have to step back, step so that you can face the enemy king when it comes forward."),
    "breakthrough": ("Pawn endings", "The breakthrough", "win", "8/ppp5/8/PPP5/6k1/8/8/6K1 w - - 0 1", "Three pawns against three. Give up two of them so that the last one can run."),
    "reti": ("Pawn endings", "Two threats with one king", "draw", "7K/8/k1P5/7p/8/8/8/8 w - - 0 1", "Your king looks too far from both pawns. Walk diagonally, so each step gets closer to both."),
    "outside": ("Pawn endings", "The outside passed pawn", "win", "8/5pk1/6p1/7p/P6P/6P1/5PK1/8 w - - 0 1", "The far pawn pulls the enemy king away. Then your king wins the pawns on the other side."),
    "bishop-trade": ("Pawn endings", "Trade into a won ending", "win", "8/8/3k4/3p4/3P1b2/4B3/4K3/8 w - - 0 1", "Before you trade the last pieces, count the pawn ending that comes out of it. This one wins."),
    "lucena": ("Rook endings", "Build a bridge", "win", "1K1k4/1P6/8/8/8/8/r7/2R5 w - - 0 1", "Check the king one file further away, then put your rook on the fourth rank so it can block the side checks."),
    "philidor": ("Rook endings", "Hold on the third rank", "draw", "3k4/R7/8/2KP4/8/7r/8/8 b - - 0 1", "Keep your rook on the rank in front of the pawn. When the pawn steps forward, go behind and give checks."),
    "rook-pawn": ("Rook endings", "Rook against a pawn", "win", "6R1/8/8/K7/5p2/8/7k/8 w - - 0 1", "Your king is far away, so the rook has to hold the pawn up from behind until the king arrives."),
    "pawn-rook": ("Rook endings", "Walk the pawn home", "draw", "8/8/5P2/8/1k2K3/8/5r2/8 w - - 0 1", "One pawn against a rook holds if your king stays beside it. Keep the other king out."),
    "queen-pawn": ("Queen endings", "Queen against a pawn", "win", "7K/8/8/8/3Q4/8/3pk3/8 w - - 0 1", "Check until the king has to stand in front of its own pawn. That gives you one free move: use it for your king, and repeat."),
    "queen-stalemate": ("Queen endings", "Save it with stalemate", "draw", "8/8/8/8/1Q6/8/1kp5/7K b - - 0 1", "With a bishop's pawn one step from queening, run to the corner. If the queen takes the pawn, it's stalemate."),
    "queen-rook": ("Queen endings", "Queen against rook", "win", "1k6/1r6/2K5/Q7/8/8/8/8 w - - 0 1", "Pass the move to the other side and the rook has to leave its king. Then look for checks that win it. Mind the stalemates."),
    "wrong-bishop": ("Bishop endings", "The wrong corner", "draw", "8/5k2/8/5K1P/8/8/4B3/8 b - - 0 1", "The bishop doesn't control the corner where the pawn queens. Get your king there and nothing can move it."),
    "bishop-diagonal": ("Bishop endings", "One diagonal is enough", "draw", "8/7k/5B2/8/8/8/6p1/2K5 w - - 0 1", "A bishop can stop a pawn from far away. Find the diagonal that covers the last square."),
    "same-win": ("Bishop endings", "Same color: push it through", "win", "1K6/1P6/2k5/8/8/8/7b/4B3 w - - 0 1", "Their bishop guards the last square. Bring yours around to challenge it on that diagonal."),
    "same-hold": ("Bishop endings", "Same color: hold the pawn", "draw", "7k/6b1/6K1/6P1/8/8/5B2/8 b - - 0 1", "Get your king in front of the pawn, on a square their bishop can't touch. Then only your bishop has to move."),
    "opposite-hold": ("Bishop endings", "Opposite colors: the blockade", "draw", "8/3k4/3b4/3P1P2/4K3/5B2/8/8 b - - 0 1", "Two pawns down and still a draw. Block on the squares their bishop can't touch and don't move from there."),
    "opposite-win": ("Bishop endings", "Opposite colors: two fronts", "win", "8/3k4/3b4/1P3P2/8/3K1B2/8/8 w - - 0 1", "Pawns far apart stretch the defense. Walk your king to the pawn that only their bishop is watching."),
    "knight-guard": ("Knight endings", "Guard from behind", "win", "8/8/8/k7/P7/8/1N6/6K1 w - - 0 1", "The knight protects the pawn from behind. If the king takes the knight, the pawn runs. Leave them there and bring your king."),
    "knight-stop": ("Knight endings", "Stop the pawn", "draw", "6k1/8/1K6/8/8/3p4/2N5/8 w - - 0 1", "A knight alone can hold a pawn. Look for the square that covers the pawn's path, or a fork if it queens."),
    "good-knight": ("Knight endings", "Good knight, bad bishop", "win", "8/3b4/2k1p3/p1p1P1p1/P1P2pP1/3K1P2/3N4/8 w - - 0 1", "Their pawns stand on the bishop's color, so it defends and never attacks. Take the square it can't reach."),
    "race-stop": ("Pawn races", "Stop theirs, then run", "win", "k7/8/8/1p6/8/1K1P4/8/8 w - - 0 1", "Count before you push. One king move deals with their pawn and still leaves yours in time."),
    "race-escort": ("Pawn races", "Clear the way first", "draw", "8/8/3kP3/6K1/8/7p/8/8 w - - 0 1", "Their pawn queens first. Push at once and yours is lost, so bring the king next to it."),
    "race-take": ("Pawn races", "Win the last pawn", "win", "8/8/7p/8/7P/5K2/1k6/8 w - - 0 1", "Both pawns are stuck, and the kings decide. Take the short way and come at the pawn from the side."),
}


def _own(session: Session, player: Player) -> list[dict]:
    """Per game, the endgame move that cost the most, where a win or a draw was still there before it."""
    rows = session.execute(
        select(Move, Game).join(Game, Game.id == Move.game_id)
        .where(Game.player_id == player.id, Move.by_player.is_(True), Move.phase == "endgame", Move.best_uci.is_not(None), Move.win_pct_loss >= mistakes.MISTAKE, Game.result != "win")
        .order_by(Game.played_at.desc(), Move.win_pct_loss.desc())
    ).all()
    out, seen = [], set()
    for m, g in rows:
        goal = "win" if 78 <= m.win_pct_before else "draw" if 42 <= m.win_pct_before <= 58 and g.result == "loss" else None
        if goal is None or g.id in seen:
            continue
        board = chess.Board(f"{m.fen_before} 0 {(m.ply + 1) // 2}")
        if chess.popcount(board.occupied) > MAX_MEN:
            continue
        truth = tablebase.local(board)
        if truth is not None and truth != (1 if goal == "win" else 0):
            continue  # the engine's evaluation was wrong about this one
        seen.add(g.id)
        out.append({
            "key": f"game-{g.id}-{m.ply}", "group": "Your games", "title": f"Against {g.opp_name}", "goal": goal, "fen": board.fen(), "color": g.color,
            "teach": f"{g.played_at:%B} {g.played_at.year}. You were {'winning' if goal == 'win' else 'holding the draw'} here and {'lost' if g.result == 'loss' else 'only drew'}.",
            "game_id": g.id, "ply": m.ply,
        })
        if len(out) == MAX_OWN:
            break
    return out


def _lesson(key: str) -> dict:
    group, title, goal, fen, teach = LESSONS[key]
    return {"key": key, "group": group, "title": title, "goal": goal, "fen": fen, "color": "white" if chess.Board(fen).turn else "black", "teach": teach, "game_id": None, "ply": None}


def catalog(session: Session, player: Player) -> dict:
    items = [_lesson(k) for k in LESSONS] + _own(session, player)
    tries: dict[str, list[bool]] = {}
    for a in session.scalars(select(EndgameAttempt).where(EndgameAttempt.player_id == player.id).order_by(EndgameAttempt.created_at, EndgameAttempt.id)):
        tries.setdefault(a.key, []).append(a.solved)
    for it in items:
        done = tries.get(it["key"], [])
        it["tries"], it["solved"] = len(done), any(done)
    return {"items": items, "solved": sum(i["solved"] for i in items)}


def _find(session: Session, player: Player, key: str) -> dict:
    if key in LESSONS:
        return _lesson(key)
    parts = key.split("-")
    if len(parts) == 3 and parts[0] == "game" and parts[1].isdigit() and parts[2].isdigit():
        m = session.scalar(select(Move).join(Game, Game.id == Move.game_id).where(Game.player_id == player.id, Move.game_id == int(parts[1]), Move.ply == int(parts[2]), Move.by_player.is_(True)))
        if m is not None and m.win_pct_before is not None:
            return {"goal": "win" if m.win_pct_before >= 65 else "draw", "fen": f"{m.fen_before} 0 {(m.ply + 1) // 2}"}
    raise LookupError("No such endgame")


def _record(session: Session, player: Player, key: str, solved: bool) -> None:
    """A slip counts once, however often the same move is tried again in a row."""
    last = session.scalar(select(EndgameAttempt).where(EndgameAttempt.player_id == player.id, EndgameAttempt.key == key).order_by(EndgameAttempt.id.desc()).limit(1))
    if not solved and last is not None and not last.solved and _now() - last.created_at < timedelta(minutes=20):
        return
    session.add(EndgameAttempt(player_id=player.id, key=key, solved=solved, created_at=_now()))
    session.commit()


def _material(board: chess.Board, us: chess.Color) -> int:
    worth = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
    return sum(v * (len(board.pieces(p, us)) - len(board.pieces(p, not us))) for p, v in worth.items())


def play(session: Session, player: Player, key: str, moves: Sequence[str]) -> dict:
    """The player has just made the last of `moves`. Says whether the result is still there and answers the move."""
    item = _find(session, player, key)
    board = chess.Board(item["fen"])
    us, goal, start = board.turn, item["goal"], _material(board, board.turn)
    alone = chess.popcount(board.occupied_co[not us]) == 1  # then mating the king is the exercise
    for uci in moves[:-1]:
        board.push(_legal(board, uci))
    if board.turn != us:
        raise ValueError("It isn't your move.")
    before = board.copy()
    mine = _legal(board, moves[-1])
    board.push(mine)
    out: dict = {"san": before.san(mine), "fen": board.fen(), "reply": None, "status": "playing", "text": "", "best": None, "kind": None, "exact": None}

    def end(status: str, text: str) -> dict:
        _record(session, player, key, status == "solved")
        return {**out, "fen": board.fen(), "status": status, "text": text}

    def over() -> dict | None:
        if board.is_checkmate():
            won = board.turn != us
            return end("solved" if won else "slipped", "Checkmate." if won else "You were checkmated.")
        drawn = "Stalemate" if board.is_stalemate() else "Not enough material to win" if board.is_insufficient_material() else \
            "The same position three times" if board.is_repetition(3) else "Fifty moves without progress" if board.is_fifty_moves() else None
        if drawn:
            return end("solved" if goal == "draw" else "slipped", f"{drawn}: a draw." + ("" if goal == "draw" else " You needed to win this one."))
        return None

    if done := over():
        return done
    session.commit()  # nothing open while the engine thinks
    need = 1 if goal == "win" else 0
    was = tablebase.moves(before)
    if was and max(was.values()) < need:
        was = None  # the tables never saw this goal as possible: leave it to the engine, as before
        exact = None
    else:
        exact = -x if (x := tablebase.result(board)) is not None else None
    out["exact"] = exact is not None
    bar = LOST_WIN if goal == "win" else LOST_DRAW
    with look._lock, open_engine() as engine:
        answers = tablebase.moves(board) if exact is not None else None
        hold = [chess.Move.from_uci(u) for u, v in answers.items() if v == max(answers.values())] if answers else None
        info = engine.analyse(board, chess.engine.Limit(time=TIME_S), root_moves=hold) if hold else engine.analyse(board, chess.engine.Limit(time=TIME_S))
        score = info["score"].pov(us).score(mate_score=100_000)
        if exact < need if exact is not None else score < bar:
            good = [chess.Move.from_uci(u) for u, v in was.items() if v >= need] if was else None
            better = engine.analyse(before, chess.engine.Limit(time=TIME_S), root_moves=good) if good else engine.analyse(before, chess.engine.Limit(time=TIME_S))
            best = better["pv"][0]
            if good or exact is not None or (better["score"].pov(us).score(mate_score=100_000) >= bar and best != mine):
                pv = info.get("pv") or []
                if best != mine:
                    out["best"] = {"uci": best.uci(), "san": before.san(best), "line": look.number_line(before, better["pv"][:8])}
                    why = mistakes.describe(before.fen(), mine.uci(), best.uci(), pv[0].uci() if pv else None, None, "endgame", False, board.is_checkmate())
                    if why["key"] not in mistakes.CATCH_ALL:
                        out["kind"] = why["title"]
                answer = f" {board.san(pv[0])} is the answer." if pv else ""
                return end("slipped", f"{out['san']} lets the {goal} slip.{answer}")
        reply = info["pv"][0]
    out["reply"] = {"uci": reply.uci(), "san": board.san(reply)}
    board.push(reply)
    if done := over():
        return done
    n = (len(moves) + 1) // 2
    if goal == "win" and not board.is_check():
        theirs = board.occupied_co[not us]
        heavy = board.pieces(chess.QUEEN, us) | board.pieces(chess.ROOK, us)
        bare = chess.popcount(theirs) == 1 and heavy and not alone
        if bare and not board.attackers_mask(not us, chess.lsb(int(heavy))) or score >= 800 and _material(board, us) - start >= 5:
            return end("solved", "That’s a won position: the rest is a checkmate you know.")
    if goal == "draw" and n >= HELD:
        return end("solved", f"You held for {HELD} moves. That’s a draw.")
    return {**out, "fen": board.fen(), "text": "Still winning." if goal == "win" else "Still a draw."}


def _legal(board: chess.Board, uci: str) -> chess.Move:
    move = chess.Move.from_uci(uci)
    if move not in board.legal_moves:
        raise ValueError(f"{uci} is not legal here")
    return move
