"""A coach's workspace: students are players the coach has imported, with homework from their own mistakes and notes.

Only public games are used, and nothing is sent to a student. With accounts on, a student's own private data stays out
of reach: a coach sees the copy they imported themselves.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DrillAttempt, Game, Player, Student
from . import mistakes
from .importer import find_player
from .prep import about_them
from .study import _now, drill_summary, study_plan

MAX_STUDENTS = 50
MAX_HOMEWORK = 40
MAX_NOTES = 200


def add(session: Session, coach: Player, handle: str) -> Student:
    p = find_player(session, handle)
    if p is None:
        raise ValueError("Import this player’s games first.")
    if p.id == coach.id:
        raise ValueError("That’s you. Choose someone else.")
    have = session.scalars(select(Student).where(Student.player_id == coach.id)).all()
    same = next((s for s in have if s.student_id == p.id), None)
    if same:
        return same
    if len(have) >= MAX_STUDENTS:
        raise ValueError(f"{MAX_STUDENTS} students is the most.")
    s = Student(player_id=coach.id, student_id=p.id, created_at=_now(), data={"homework": [], "notes": []})
    session.add(s)
    session.commit()
    return s


def get(session: Session, coach: Player, sid: int) -> Student | None:
    s = session.get(Student, sid)
    return s if s is not None and s.player_id == coach.id else None


def _homework(session: Session, player: Player, items: list[dict], names: dict | None = None) -> list[dict]:
    if not items:
        return []
    names = mistakes.named(session, player) if names is None else names
    tries = list(session.scalars(select(DrillAttempt).where(DrillAttempt.player_id == player.id).order_by(DrillAttempt.attempted_at)))
    out = []
    for h in items:
        done = {(a.game_id, a.ply): a.correct for a in tries
                if a.attempted_at.isoformat() >= h["created_at"] and names.get((a.game_id, a.ply), ("",))[0] == h["concept"]}
        out.append({**h, "title": mistakes.CONCEPTS[h["concept"]][1], "done": min(len(done), h["count"]), "solved": sum(done.values()), "complete": len(done) >= h["count"],
                    "late": bool(h["due"]) and len(done) < h["count"] and h["due"] < _now().date().isoformat()})
    return out


def _top(names: dict, n: int = 3) -> list[dict]:
    count: dict[str, int] = {}
    for key, _ in names.values():
        if key not in mistakes.CATCH_ALL:
            count[key] = count.get(key, 0) + 1
    return [{"key": k, "title": mistakes.CONCEPTS[k][1], "count": c} for k, c in sorted(count.items(), key=lambda x: -x[1])[:n]]


def _base(session: Session, s: Student, p: Player, names: dict) -> dict:
    last = session.execute(select(Game.played_at, Game.player_rating).where(Game.player_id == p.id).order_by(Game.played_at.desc()).limit(1)).one_or_none()
    hw = _homework(session, p, s.data["homework"], names)
    return {"id": s.id, "handle": p.handle, "name": p.display_name, "platform": p.platform, "last_game": last[0].isoformat() if last else None, "rating": last[1] if last else None,
            "mistakes": _top(names), "open_homework": sum(not h["complete"] for h in hw), "homework": hw}


def listing(session: Session, coach: Player) -> list[dict]:
    rows = session.execute(select(Student, Player).join(Player, Player.id == Student.student_id).where(Student.player_id == coach.id).order_by(Student.id)).all()
    return [_base(session, s, p, mistakes.named(session, p)) for s, p in rows]


def _theirs(t: dict) -> str:
    if t["drills"]["dimension"] == "time_pressure":
        return "They lose the most when short of time. Play a few increment games and agree on a clock target for move 20."
    return "Go through a few of their positions of this kind together, then have them play a training game that aims for one."


def _progress(session: Session, p: Player) -> list[dict]:
    """Win chance given away per move, month by month, for analyzed games."""
    months: dict[str, list[float]] = {}
    for at, loss in session.execute(select(Game.played_at, Game.avg_win_pct_loss).where(Game.player_id == p.id, Game.avg_win_pct_loss.is_not(None)).order_by(Game.played_at)):
        months.setdefault(at.strftime("%Y-%m"), []).append(loss)
    return [{"month": m, "games": len(v), "loss_per_move": round(sum(v) / len(v), 2)} for m, v in list(months.items())[-12:]]


def detail(session: Session, s: Student) -> dict:
    p = session.get(Player, s.student_id)
    names = mistakes.named(session, p)
    plan = study_plan(session, p)
    top = _top(names)
    lesson = [
        {"title": f"Warm-up: {t['title'].lower()}", "text": mistakes.CONCEPTS[t["key"]][3], "concept": t["key"], "count": min(5, t["count"])} for t in top[:1]
    ] + [{"title": t["title"], "text": _theirs(t), "concept": None, "count": None} for t in plan["train"][:2]] + [
        {"title": f"Review: {r['title']}", "text": about_them(r["action"]), "concept": None, "count": None} for r in plan["review"][:1]
    ] + [{"title": f"Homework: {t['title'].lower()}", "text": f"{t['count']} positions from their own games.", "concept": t["key"], "count": min(8, t["count"])} for t in top[1:2]]
    games = {g.id: g for g in session.scalars(select(Game).where(Game.id.in_([n["game_id"] for n in s.data["notes"] if n["game_id"]])))}
    notes = [{**n, "game": f"vs {games[n['game_id']].opp_name}, {games[n['game_id']].played_at.date()}" if n["game_id"] in games else None} for n in s.data["notes"]]
    return {**_base(session, s, p, names), "lesson": lesson, "notes": notes, "progress": _progress(session, p), "drills": drill_summary(session, p), "all_mistakes": _top(names, 12)}


def _save(session: Session, s: Student, **change) -> None:
    s.data = {**s.data, **change}
    session.commit()


def _next_id(items: list[dict]) -> int:
    return max((x["id"] for x in items), default=0) + 1


def assign(session: Session, s: Student, concept: str, count: int, due: str | None) -> None:
    if concept not in mistakes.CONCEPTS:
        raise ValueError("Unknown kind of mistake.")
    if due:
        date.fromisoformat(due)
    items = s.data["homework"]
    if len(items) >= MAX_HOMEWORK:
        raise ValueError(f"{MAX_HOMEWORK} assignments is the most. Remove a finished one first.")
    p = session.get(Player, s.student_id)
    have = sum(key == concept for key, _ in mistakes.named(session, p).values())
    if not have:
        raise ValueError("There are no such mistakes in their analyzed games.")
    _save(session, s, homework=[*items, {"id": _next_id(items), "concept": concept, "count": min(count, have), "due": due, "created_at": _now().isoformat()}])


def note(session: Session, s: Student, text: str, game_id: int | None, ply: int | None) -> None:
    if game_id is not None:
        g = session.get(Game, game_id)
        if g is None or g.player_id != s.student_id:
            raise ValueError("That game isn’t one of this student’s.")
    items = s.data["notes"]
    if len(items) >= MAX_NOTES:
        raise ValueError(f"{MAX_NOTES} notes is the most. Delete one first.")
    _save(session, s, notes=[*items, {"id": _next_id(items), "text": text.strip(), "game_id": game_id, "ply": ply, "created_at": _now().isoformat()}])


def remove(session: Session, s: Student, kind: str, item_id: int) -> bool:
    items = s.data[kind]
    left = [x for x in items if x["id"] != item_id]
    if len(left) == len(items):
        return False
    _save(session, s, **{kind: left})
    return True


def my_homework(session: Session, player: Player) -> list[dict]:
    """Homework set for this player by anyone coaching them on this server (or in the same account)."""
    rows = session.execute(select(Student, Player).join(Player, Player.id == Student.player_id).where(Student.student_id == player.id, Player.user_id == player.user_id)).all()
    return [{**h, "coach": c.display_name} for s, c in rows for h in _homework(session, player, s.data["homework"]) if not h["complete"]]
