"""The coach chat.

With an OpenAI API key: the model answers through tool calls (Responses API) and every number in
its answer is checked against the tool results; an answer with invented numbers is sent back for a
rewrite, and flagged if it still fails.

Without a key: a deterministic offline coach answers the common questions from the same insight
cards, so the demo works with no external service.
"""

import json
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Player
from . import repertoire
from .chat_tools import TOOL_SPECS, dumps, normalize, repertoire_for_chat, run_tool, search_insights, tokens

INSTRUCTIONS = """You are Repertoire Coach, a chess coach who answers questions about one player's own games.

Rules:
- Use only facts and numbers from tool results. Never estimate, invent or round differently.
- Always call get_insights first; call other tools for exact figures or example games.
- State the sample size (games) for every claim. If a finding is "insufficient" or "neutral", say plainly that the evidence isn't clear.
- Results vs. expectation are percentage points relative to what the Elo ratings predict. Win-chance loss is per move.
- Never say an opening *caused* a result. Separate "how the opening goes" (eval leaving the opening) from results.
- Be concise: 3-6 sentences, then at most 3 bullet points of concrete study advice. Refer to example games by opponent and date.
"""

MAX_ROUNDS = 6


@dataclass
class ChatResult:
    answer: str
    mode: str  # "llm" | "offline"
    citations: list[dict] = field(default_factory=list)
    insights_used: list[str] = field(default_factory=list)
    unverified_numbers: list[str] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)


# --- usage limits (in memory; fine for a single-process portfolio deployment) -------------------
_usage: dict[tuple[str, str], int] = defaultdict(int)


def check_limit(username: str) -> bool:
    today = time.strftime("%Y-%m-%d")
    key = (username.lower(), today)
    if _usage[key] >= settings.chat_daily_limit:
        return False
    if settings.accounts:  # everyone together, so the AI bill has a ceiling
        if _usage[("", today)] >= settings.chat_daily_limit_total:
            return False
        _usage[("", today)] += 1
    _usage[key] += 1
    return True


# --- number verification --------------------------------------------------------------------------
_NUM = re.compile(r"(?<![\w.])[-+−]?\d+(?:\.\d+)?")


def _numbers_in(obj: Any, out: set[str]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        x = abs(float(obj))
        for v in (x, round(x, 1), round(x), round(x, 2), x / 100, x * 100):
            out.add(f"{v:g}")
            out.add(f"{v:.1f}")
        return
    if isinstance(obj, str):
        for m in _NUM.findall(obj):
            _numbers_in(float(m.replace("−", "-")), out)
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _numbers_in(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _numbers_in(v, out)


def unverified_numbers(answer: str, sources: list[Any]) -> list[str]:
    allowed: set[str] = set()
    for s in sources:
        _numbers_in(s, allowed)
    bad = []
    for m in _NUM.findall(answer):
        x = abs(float(m.replace("−", "-")))
        if x <= 12 and x == int(x):
            continue  # small counts, list numbers, move numbers
        if 1900 <= x <= 2100 and x == int(x):
            continue  # years
        if f"{x:g}" not in allowed and f"{x:.1f}" not in allowed:
            bad.append(m)
    return bad


# --- citations ---------------------------------------------------------------------------------------
def _collect(tool_name: str, result: Any, citations: dict, insights_used: list[str]) -> None:
    if tool_name == "get_insights":
        for card in result:
            insights_used.append(card["key"])
            for e in (card.get("data") or {}).get("evidence") or []:
                citations.setdefault((e["game_id"], e["ply"]), {"game_id": e["game_id"], "ply": e["ply"], "label": f"{card['label']}: {e['san']}"})
    if tool_name == "check_repertoire":
        for d in result.get("your_deviations", [])[:3]:
            played = d["played_instead"][0]["san"] if d["played_instead"] else "?"
            for gid in d["game_ids"][:1]:
                citations.setdefault((gid, d["ply"]), {"game_id": gid, "ply": d["ply"], "label": f"{played} instead of your usual {d['usual_move']}"})
        for sp in result.get("opponent_surprises", [])[:2]:
            for gid in sp["game_ids"][:1]:
                citations.setdefault((gid, sp["ply"]), {"game_id": gid, "ply": sp["ply"], "label": f"Surprise: {sp['move']}"})
    if tool_name == "find_games":
        for g in result:
            citations.setdefault((g["game_id"], 0), {"game_id": g["game_id"], "ply": 0, "label": f"{g['result']} vs {g['opponent']}, {g['date']}"})


# --- LLM path ------------------------------------------------------------------------------------------
def _output_text(resp: dict) -> str:
    if isinstance(resp.get("output_text"), str):
        return resp["output_text"]
    parts = []
    for item in resp.get("output", []):
        if item.get("type") == "message":
            for c in item.get("content", []):
                if c.get("type") in ("output_text", "text"):
                    parts.append(c.get("text", ""))
    return "".join(parts).strip()


def llm_chat(session: Session, player: Player, messages: list[dict], client: httpx.Client | None = None) -> ChatResult:
    own = client is None
    client = client or httpx.Client(
        base_url=settings.openai_base_url,
        headers={"Authorization": f"Bearer {settings.openai_api_key}"},
        timeout=60,
    )
    history = [{"role": m["role"], "content": m["content"]} for m in messages[-12:]]
    context: list[Any] = list(history)
    sources: list[Any] = [m["content"] for m in history if m["role"] == "user"]
    citations: dict = {}
    insights_used: list[str] = []
    calls: list[dict] = []
    rewrite_requested = False
    try:
        for _ in range(MAX_ROUNDS):
            body = {
                "model": settings.openai_model,
                "instructions": INSTRUCTIONS + f"\nThe player is {player.display_name} (Lichess).",
                "input": context,
                "tools": TOOL_SPECS,
            }
            session.commit()  # give the database connection back while the answer is written
            r = client.post("/responses", json=body)
            if r.status_code >= 400:
                raise RuntimeError(f"OpenAI API error {r.status_code}: {r.text[:300]}")
            resp = r.json()
            output = resp.get("output", [])
            fcalls = [o for o in output if o.get("type") == "function_call"]
            if fcalls:
                context.extend(output)  # keep reasoning + call items, as the API requires
                for fc in fcalls:
                    args = json.loads(fc.get("arguments") or "{}")
                    try:
                        result = run_tool(session, player, fc["name"], args)
                    except Exception as exc:  # report tool errors to the model instead of failing
                        result = {"error": str(exc)}
                    sources.append(result)
                    calls.append({"name": fc["name"], "arguments": args})
                    _collect(fc["name"], result, citations, insights_used)
                    context.append({"type": "function_call_output", "call_id": fc["call_id"], "output": dumps(result)})
                continue

            answer = _output_text(resp)
            bad = unverified_numbers(answer, sources)
            if bad and not rewrite_requested:
                rewrite_requested = True
                context.extend(output)
                context.append(
                    {
                        "role": "user",
                        "content": "Check: these numbers in your answer don't appear in any tool result: "
                        + ", ".join(bad)
                        + ". Rewrite the answer using only numbers from tool results (call tools if needed). Don't mention this check.",
                    }
                )
                continue
            return ChatResult(answer, "llm", list(citations.values())[:6], list(dict.fromkeys(insights_used)), bad, calls)
        return ChatResult(
            "I couldn't finish that answer. Try asking a narrower question.", "llm", list(citations.values())[:6], insights_used, [], calls
        )
    finally:
        if own:
            client.close()


# --- offline path ----------------------------------------------------------------------------------------
GENERIC_OPENING_WORDS = {"defense", "defence", "game", "opening", "system", "attack", "variation", "gambit"}


def _pick_openings(session: Session, player: Player, question: str) -> list[dict]:
    q = normalize(question)
    color = "white" if re.search(r"\b(as|with) white\b", q) else "black" if re.search(r"\b(as|with) black\b", q) else None
    hits: list[dict] = []
    # A named variation ("Sicilian Defense: Najdorf Variation") first, then the opening family.
    raw = question.lower().replace("’", "'")
    for group in ("variation", "family"):
        rows = run_tool(session, player, "get_opening_stats", {"name_contains": None, "color": color, "group_by": group})
        # Variations must be named in full ("Sicilian Defense: Najdorf Variation"), before any alias expansion.
        hits = [r for r in rows if (":" in r["name"] and r["name"].lower() in raw) or (group == "family" and r["name"].lower() in q)]
        if hits:
            break
    if not hits:
        hits = [r for r in rows if tokens(r["name"]) and tokens(r["name"]) <= tokens(q)]
    if not hits:
        qt = tokens(q)
        hits = [r for r in rows if len(tokens(r["name"]) & qt) >= 2 or (qt & tokens(r["name"]) - GENERIC_OPENING_WORDS)]
    return hits


def _named_opening(question: str) -> str | None:
    """The opening a question names, if it names one ("the Grob Attack"), even one the player never played."""
    nick = re.search(r"\b(orangutan|bongcloud|grob|sokolsky|polish opening|hippo(?:potamus)?|fried liver)\b", question, re.I)
    if nick:
        return nick.group(1)
    m = re.search(r"\b(?:the|in|play)\s+((?:[A-Z][\w'-]*\s+){0,3}(?:Defen[cs]e|Gambit|Attack|Opening|Game|System|Variation)\b)", question)
    return m.group(1).strip() if m else None


def _bullet(card: dict) -> str:
    # Opening claims already start with their name.
    return f"• {card['claim']}" if card["dimension"] == "opening" else f"• {card['label']}: {card['claim']}"


def offline_chat(session: Session, player: Player, messages: list[dict]) -> ChatResult:
    question = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    ql = question.lower()
    citations: dict = {}
    used: list[str] = []
    lines: list[str] = []

    openings = _pick_openings(session, player, question)
    speeds = [sp for sp in ("ultrabullet", "bullet", "blitz", "rapid", "classical", "correspondence") if re.search(rf"\b{sp}\b", ql)]
    color_q = "white" if re.search(r"\b(as|with|playing) white\b", ql) else "black" if re.search(r"\b(as|with|playing) black\b", ql) else None
    asks_games = any(w in ql for w in ("show me", "example", "a game", "games i lost", "game i lost", "games i won", "game i won", "recent loss", "recent win"))
    named = _named_opening(question)
    if asks_games:
        result = "loss" if any(w in ql for w in ("lost", "loss", "lose")) else "win" if any(w in ql for w in ("won", "win")) else None
        games = run_tool(session, player, "find_games", {"opening": openings[0]["name"] if openings else None, "color": color_q, "result": result, "limit": 3})
        _collect("find_games", games, citations, used)
        if games:
            lines.append("Here are your most recent matching games:")
            for g in games:
                lines.append(f"• {g['date']}: {g['result']} as {g['color']} vs {g['opponent']} ({g['opponent_rating']}), {g['opening']}")
        else:
            lines.append("I couldn't find games matching that.")
    elif "rating" in ql and not openings:
        s = run_tool(session, player, "get_summary", {"color": None})
        o = s["overall"]
        lines.append(
            f"Your current rating is {s['current_rating']}. Across {o['games']} games you score {o['score_pct']}% against an expected "
            f"{o['expected_pct']}% from the ratings ({o['delta_pct']:+.1f} points)."
        )
    elif (speeds or color_q) and not openings and not named and not any(w in ql for w in ("usually play", "what do i play", "what openings do i play", "my openings")):
        s = run_tool(session, player, "get_summary", {"color": None})
        by_speed = {k.lower(): v for k, v in s["by_speed"].items()}  # "ultraBullet"
        picks = [(f"in {sp}", by_speed.get(sp)) for sp in speeds] or [(f"with {color_q.title()}", s["by_color"].get(color_q))]
        for where, st in picks:
            if not st or not st["games"]:
                lines.append(f"You have no games {where} in the data.")
            elif st["confidence"] == "insufficient":
                lines.append(f"{where.capitalize()} you have only {st['games']} games, which isn't enough to judge: you score {st['score_pct']}%.")
            else:
                lines.append(
                    f"{where.capitalize()} you score {st['score_pct']}% against an expected {st['expected_pct']}% over {st['games']} games "
                    f"({st['delta_pct']:+.1f} points)."
                )
    elif "endgame" in ql and any(w in ql for w in ("which", "reach", "most", "kinds", "types")):
        from . import style as style_svc  # imported here: style uses chat helpers

        f = style_svc.facts(session, player)
        _collect("get_playing_style", {"endgames": f["endgames"]}, citations, used)
        if f["endgames"]:
            lines.append(f"You reach an endgame in {f['endgame_reached_pct']}% of your games. The most common:")
            for e in f["endgames"][:4]:
                lines.append(f"• {e['type']}: {e['games']} games, you score {e['score_pct']}%")
        else:
            lines.append("Not enough of your games reach an endgame to say.")
    elif color_q and any(w in ql for w in ("usually play", "what do i play", "what openings do i play", "my openings")):
        from . import style as style_svc  # imported here: style uses chat helpers

        f = style_svc.facts(session, player)
        top = (f["openings"] or {}).get(color_q) or []
        _collect("get_playing_style", {"openings": {color_q: top}}, citations, used)
        if top:
            lines.append(f"Your main openings as {color_q}:")
            lines += [f"• {o['name']}: {o['games']} games ({o['share_pct']}%), you score {o['score_pct']}%" for o in top[:4]]
        else:
            lines.append(f"You have no games as {color_q} yet.")
    elif named and not openings:
        lines.append(f"You have no games in the {named} in your analyzed games, so there's nothing to judge yet.")
    elif any(w in ql for w in ("my style", "playing style", "what kind of player", "what openings should", "new opening", "how can i improve", "how do i improve", "how to improve")):
        from . import style as style_svc  # imported here: style uses chat helpers

        f = style_svc.facts(session, player)
        lines.append(style_svc.write(f, style_svc.plan(session, player, f), None)["text"].replace("## ", "").replace("**", ""))
    elif any(w in ql for w in ("repertoire", "deviate", "deviation", "my lines", "stick to", "book", "surprise", "out of theory", "preparation")):
        report = repertoire.check(session, player)
        lines.append(repertoire.describe(report))
        _collect("check_repertoire", repertoire_for_chat(report), citations, used)
    elif openings:
        for o in openings[:2]:
            name = f"the {o['name']} as {o['color']}"
            if o["confidence"] == "insufficient":
                lines.append(f"In {name} you have only {o['games']} games, which isn't enough to judge.")
                continue
            verdict = {
                "significant": "clearly above" if (o["delta_pct"] or 0) > 0 else "clearly below",
                "inconclusive": "not clearly different from",
            }[o["confidence"]]
            lo, hi = o["delta_ci95"] or (None, None)
            lines.append(
                f"In {name} you score {o['score_pct']}% against an expected {o['expected_pct']}% over {o['games']} games "
                f"({o['delta_pct']:+.1f} points; 95% range {lo:+.1f} to {hi:+.1f}), so your results are {verdict} what your ratings predict."
            )
            ex = o["after_move_12"]
            if ex is not None:
                how = "you usually come out of the opening fine" if ex["median_eval_pawns"] >= -0.3 else "you tend to come out of the opening worse"
                lines.append(
                    f"After move 12 you were better in {ex['games_better']} of {ex['games_with_eval']} games and worse in "
                    f"{ex['games_worse']} (median {ex['median_eval_pawns']:+.1f} pawns), so {how}."
                )
            games = run_tool(session, player, "find_games", {"opening": o["name"], "color": o["color"], "result": "loss", "limit": 3})
            _collect("find_games", games, citations, used)
        # Link to the position-type finding most relevant to the opening's structure.
        for card in search_insights(session, player, "closed center time pressure", kind="weakness", k=3):
            if card["dimension"] in ("structure", "tension", "time_pressure"):
                lines.append(f"Related: {card['claim']}")
                _collect("get_insights", [card], citations, used)
                break
    elif any(w in ql for w in ("weak", "strength", "improve", "study", "work on", "style", "good at", "bad at")):
        cards = search_insights(session, player, "weaknesses strengths", k=8)
        weak = [c for c in cards if c["kind"] == "weakness"][:3]
        strong = [c for c in cards if c["kind"] == "strength"][:2]
        if weak:
            lines.append("Clearest weaknesses:")
            lines += [_bullet(c) for c in weak]
        if strong:
            lines.append("Clearest strengths:")
            lines += [_bullet(c) for c in strong]
        if not weak and not strong:
            lines.append("There isn't enough evidence yet for any strength or weakness: none passes the statistical checks. More analyzed games will help.")
        _collect("get_insights", weak + strong, citations, used)
    else:
        topic = None
        for words, query in (
            (("time", "clock", "flag"), "time pressure"),
            (("endgame", "ending"), "endgame"),
            (("middlegame",), "middlegame"),
            (("closed", "calm", "positional", "quiet"), "closed center calm"),
            (("open", "sharp", "tactic", "attack"), "open center sharp opposite-side castling"),
        ):
            if any(w in ql for w in words):
                topic = query
                break
        if topic:
            dim_key = {"time pressure": ("time_pressure", "time"), "endgame": ("phase", "endgame"), "middlegame": ("phase", "middlegame"),
                       "closed center calm": ("structure", "closed")}.get(topic) or (("tension", "sharp") if "sharp" in ql else None)
            if dim_key:
                b = run_tool(session, player, "get_breakdown", {"dimension": dim_key[0]})
                g = next((g for g in b["groups"] if dim_key[1] in g["label"].lower()), None)
                if g and g["moves"] >= 30:
                    lines.append(
                        f"In {g['label'].lower()} you lose {g['win_pct_loss_per_move']} win-chance points per move, against "
                        f"{g['comparison_win_pct_loss_per_move']} in {g['compared_with']} ({g['moves']} moves in {g['games']} games)."
                    )
                    _collect("get_breakdown", b, citations, used)
                elif g:
                    lines.append(f"There are only {g['moves']} analyzed moves in {g['label'].lower()}, which isn't enough to judge.")
                else:
                    lines.append(f"There are too few analyzed moves for that ({topic}) to judge on its own.")
            cards = search_insights(session, player, topic, k=3)
            cards = [c for c in cards if c["dimension"] != "opening"] or cards
            lines += [_bullet(c) for c in cards[:2]]
            _collect("get_insights", cards[:2], citations, used)
        else:
            s = run_tool(session, player, "get_summary", {"color": None})
            o = s["overall"]
            lines.append(
                f"Across {o['games']} games you score {o['score_pct']}% against an expected {o['expected_pct']}% "
                f"({o['delta_pct']:+.1f} points). Ask me about a specific opening (\"Do I play the Sicilian well?\"), "
                "your strengths and weaknesses, time pressure, or endgames."
            )

    lines.append(
        "(Offline coach: answers come straight from your statistics. Add an OpenAI API key on the server for free-form questions.)"
    )
    return ChatResult("\n".join(lines), "offline", list(citations.values())[:6], list(dict.fromkeys(used)), [], [])


def chat(session: Session, player: Player, messages: list[dict]) -> ChatResult:
    if settings.openai_api_key:
        return llm_chat(session, player, messages)
    return offline_chat(session, player, messages)
