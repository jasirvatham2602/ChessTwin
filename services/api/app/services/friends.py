"""Friends: requests, blocks, and scores against each other's shared twins. No chat, on purpose.

What a friend can see is the username, the shared twin with its print, the games between the two, and how alike their
styles are. Asking never reveals whether someone exists, has ignored you or has blocked you.
"""

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session, defer

from ..models import Block, Friendship, GuestGame, Player, Share, User
from . import shares, similar
from .study import _now

MAX_FRIENDS = 200
MAX_WAITING = 50  # requests one person can have open


def _pair(a: int, b: int):
    return or_(and_(Friendship.from_id == a, Friendship.to_id == b), and_(Friendship.from_id == b, Friendship.to_id == a))


def between(session: Session, a: int, b: int) -> Friendship | None:
    return session.scalar(select(Friendship).where(_pair(a, b)))


def are_friends(session: Session, a: int, b: int) -> bool:
    f = between(session, a, b)
    return bool(f and f.accepted)


def _blocked(session: Session, a: int, b: int) -> bool:
    return session.scalar(select(func.count()).select_from(Block).where(or_(and_(Block.user_id == a, Block.blocked_id == b), and_(Block.user_id == b, Block.blocked_id == a)))) > 0


def ask(session: Session, me: int, them: int, at_once: bool = False) -> str:
    """'friends' or 'sent'. A block looks like any other request."""
    if me == them:
        raise ValueError("That’s you.")
    if _blocked(session, me, them):
        return "sent"
    f = between(session, me, them)
    if f is None:
        if session.scalar(select(func.count()).select_from(Friendship).where(Friendship.from_id == me, Friendship.accepted.is_(False))) >= MAX_WAITING:
            raise ValueError("You have a lot of requests waiting. Let some be answered first.")
        f = Friendship(from_id=me, to_id=them, created_at=_now(), accepted=False, ignored=False)
        session.add(f)
    if not f.accepted and (at_once or f.to_id == me):  # face to face, or they had asked already
        for who in (me, them):
            if session.scalar(select(func.count()).select_from(Friendship).where(or_(Friendship.from_id == who, Friendship.to_id == who), Friendship.accepted.is_(True))) >= MAX_FRIENDS:
                raise ValueError(f"{MAX_FRIENDS} friends is the most.")
        f.accepted, f.ignored = True, False
    session.commit()
    return "friends" if f.accepted else "sent"


def owner(session: Session, share: Share) -> int | None:
    return session.scalar(select(Player.user_id).where(Player.id == share.player_id))


def ask_by_code(session: Session, me: int, code: str) -> tuple[str, str]:
    found = shares.find(session, code)
    if found is None:
        raise LookupError
    share, q = found
    them = owner(session, share)
    if them is None:
        raise LookupError
    return ask(session, me, them, at_once=bool(q and q.adds_friend)), share.nickname


def ask_by_name(session: Session, me: int, name: str) -> None:
    them = session.scalar(select(User).where(User.username == name.strip().lower(), User.findable.is_(True)))
    if them is not None:
        ask(session, me, them.id)


def answer(session: Session, me: int, them: int, what: str) -> bool:
    f = between(session, me, them)
    if f is None:
        return False
    if what == "accept" and f.to_id == me and not f.accepted:
        ask(session, me, them)
    elif what == "ignore" and f.to_id == me and not f.accepted:
        f.ignored = True
    elif what in ("remove", "block"):
        session.delete(f)
        if what == "block":
            session.add(Block(user_id=me, blocked_id=them))
    else:
        return False
    session.commit()
    return True


def unblock(session: Session, me: int, them: int) -> None:
    session.execute(delete(Block).where(Block.user_id == me, Block.blocked_id == them))
    session.commit()


def _share_of(session: Session, user_id: int) -> Share | None:
    return session.scalar(
        select(Share).join(Player, Player.id == Share.player_id).where(Player.user_id == user_id, Share.kind == "twin", Share.active.is_(True)).options(defer(Share.weights)).order_by(Share.id.desc()).limit(1)
    )


def _score(session: Session, guest: int, host: int) -> dict:
    """How `guest` has done against the twins of `host`."""
    rows = dict(session.execute(
        select(GuestGame.result, func.count()).join(Share, Share.id == GuestGame.share_id).join(Player, Player.id == Share.player_id)
        .where(GuestGame.user_id == guest, Player.user_id == host, GuestGame.result.is_not(None)).group_by(GuestGame.result)
    ).all())
    return {"won": rows.get("win", 0), "drawn": rows.get("draw", 0), "lost": rows.get("loss", 0)}


def _last(session: Session, guest: int, host: int) -> GuestGame | None:
    return session.scalar(
        select(GuestGame).join(Share, Share.id == GuestGame.share_id).join(Player, Player.id == Share.player_id)
        .where(GuestGame.user_id == guest, Player.user_id == host, GuestGame.result.is_not(None)).order_by(GuestGame.moved_at.desc(), GuestGame.id.desc()).limit(1)
    )


def _news(g: GuestGame) -> dict:
    """The last game a friend played against your twin."""
    ends = {"checkmate": "By checkmate", "resign": "By resignation", "timeout": "On time"}
    n = (len(g.moves) + 1) // 2
    board = shares._board(g)
    return {"result": g.result, "text": f"{ends.get(g.ending or '', 'A draw')} on move {n}", "fen": board.fen(), "last": g.moves[-1] if g.moves else None,
            "color": "black" if g.color == "white" else "white", "reaction": g.reaction, "at": g.moved_at.isoformat()}


def react(session: Session, me: int, them: int, reaction: str) -> bool:
    g = _last(session, them, me) if are_friends(session, me, them) else None
    if g is None:
        return False
    g.reaction, g.seen = reaction, True
    session.commit()
    return True


def listing(session: Session, me: int) -> dict:
    user = session.get(User, me)
    rows = list(session.scalars(select(Friendship).where(or_(Friendship.from_id == me, Friendship.to_id == me)).order_by(Friendship.id)))
    others = {f.to_id if f.from_id == me else f.from_id for f in rows}
    names = dict(session.execute(select(User.id, User.username).where(User.id.in_(others))).all())
    own = _share_of(session, me)
    out: dict = {"print": own.data.get("print") if own else None, "username": user.username, "findable": user.findable, "friends": [], "requests": [], "sent": [], "blocked": []}
    for f in rows:
        them = f.to_id if f.from_id == me else f.from_id
        base = {"id": them, "username": names[them]}
        if not f.accepted:
            if f.from_id == me:
                out["sent"].append(base)
            elif not f.ignored:
                out["requests"].append(base)
            continue
        share = _share_of(session, them)
        mine, theirs = _last(session, me, them), _last(session, them, me)
        out["friends"].append({
            **base, "twin": {"code": share.code, "name": share.nickname, "print": share.data.get("print")} if share else None,
            "you": _score(session, me, them), "them": _score(session, them, me),
            "reaction": mine.reaction if mine else None,
            "news": _news(theirs) if theirs else None,
            # They beat your twin and you haven't answered since.
            "rematch": bool(share and theirs and theirs.result == "win" and (mine is None or mine.moved_at < theirs.moved_at)),
        })
    out["blocked"] = [{"id": i, "username": n} for i, n in session.execute(select(User.id, User.username).join(Block, Block.blocked_id == User.id).where(Block.user_id == me)).all()]
    return out


def match(session: Session, me: int, them: int) -> dict | None:
    """The style match of two friends who both share a twin."""
    if not are_friends(session, me, them):
        return None
    a, b = _share_of(session, me), _share_of(session, them)
    missing = "you" if a is None or not a.data.get("print") else "them" if b is None or not b.data.get("print") else None
    if missing:
        return {"state": "missing", "who": missing}
    x, y = (similar._sample(session, session.get(Player, s.player_id)) for s in (a, b))
    if x is None or y is None:
        return {"state": "missing", "who": "you" if x is None else "them"}
    score, lo, hi = similar._closeness(x, y)
    return {"state": "ready", "name": b.nickname, "closeness": round(score, 2), "range": [round(lo, 2), round(hi, 2)], "shared": similar._shared(x, y), "you": a.data["print"], "them": b.data["print"]}
