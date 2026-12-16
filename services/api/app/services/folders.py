"""Tournament folders: the opponents, lines and notes for one event, and a summary to take along."""

import io

import chess
import chess.pgn
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Player, TournamentFolder
from . import prep
from .importer import find_player
from .study import _now

MAX_FOLDERS = 30


def _check_line(text: str) -> str:
    """A line as clean movetext, or a ValueError saying which move doesn't work."""
    board, sans = chess.Board(), []
    game = chess.pgn.read_game(io.StringIO(text))
    if game is not None and not game.errors and game.next() is not None:
        for move in game.mainline_moves():
            sans.append(board.san(move))
            board.push(move)
    if not sans:
        raise ValueError(f"“{text[:40]}” isn’t a line of legal moves from the start position.")
    return " ".join(f"{i // 2 + 1}. {s}" if i % 2 == 0 else s for i, s in enumerate(sans))


def clean(body: dict) -> dict:
    seen, opponents = set(), []
    for o in body["opponents"]:
        h = o["handle"].strip().lower()
        if not h or h in seen:
            continue
        seen.add(h)
        opponents.append({**o, "handle": h, "lines": [_check_line(x) for x in o["lines"] if x.strip()]})
    return {"name": body["name"].strip() or "Tournament", "date": body.get("date") or None, "notes": body["notes"], "opponents": opponents}


def _out(session: Session, f: TournamentFolder) -> dict:
    out = {"id": f.id, **f.data}
    out["opponents"] = []
    for o in f.data["opponents"]:
        p = find_player(session, o["handle"])
        out["opponents"].append({**o, "name": p.display_name if p else o["handle"].split(":")[-1], "imported": p is not None})
    return out


def listing(session: Session, player: Player) -> list[dict]:
    return [_out(session, f) for f in session.scalars(select(TournamentFolder).where(TournamentFolder.player_id == player.id).order_by(TournamentFolder.id.desc()))]


def save(session: Session, player: Player, body: dict, folder_id: int | None = None) -> dict | None:
    data = clean(body)
    if folder_id is None:
        if len(session.scalars(select(TournamentFolder.id).where(TournamentFolder.player_id == player.id)).all()) >= MAX_FOLDERS:
            raise ValueError(f"You can keep {MAX_FOLDERS} folders. Delete one first.")
        f = TournamentFolder(player_id=player.id, created_at=_now(), data=data)
        session.add(f)
    else:
        f = get(session, player, folder_id)
        if f is None:
            return None
        f.data = data
    session.commit()
    return _out(session, f)


def get(session: Session, player: Player, folder_id: int) -> TournamentFolder | None:
    f = session.get(TournamentFolder, folder_id)
    return f if f is not None and f.player_id == player.id else None


def summary(session: Session, player: Player, f: TournamentFolder) -> str:
    """Markdown to print or keep on a phone. Everything about an opponent comes from their stored games."""
    d = f.data
    out = [f"# {d['name']}", ""]
    if d["date"]:
        out += [f"Date: {d['date']}", ""]
    if d["notes"]:
        out += [d["notes"], ""]
    for o in d["opponents"]:
        p = find_player(session, o["handle"])
        out += [f"## {p.display_name if p else o['handle']}", ""]
        if o["note"]:
            out += [o["note"], ""]
        if o["surprise"]:
            out += [f"Opening surprise: {o['surprise']}", ""]
        if o["lines"]:
            out += ["Lines to remember:", "", *[f"- {x}" for x in o["lines"]], ""]
        if p is None:
            out += ["Their games haven’t been imported.", ""]
            continue
        r = prep.prepare(session, player, p)
        for side, key in (("White", "as_white"), ("Black", "as_black")):
            x = r[key]
            out.append(f"### When you have {side}")
            out.append("")
            for row in x["their_openings"][:3]:
                out.append(f"- {row['name']}: {row['their_share_pct']}% of their games ({row['their_stats']['games']})")
            if x["expected_line"]["moves"]:
                out.append(f"- A likely line: {x['expected_line']['moves']}")
            if not x["their_openings"]:
                out.append("- No stored games on this side.")
            out.append("")
        if r["their_weaknesses"]:
            out += ["Weaker in:", "", *[f"- {w['label']}" for w in r["their_weaknesses"][:3]], ""]
    out += ["---", "", "Based on the games stored in ChessTwin. People change their openings, so treat these as likely, not certain.", ""]
    return "\n".join(out)
