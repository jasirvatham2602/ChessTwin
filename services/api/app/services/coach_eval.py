"""Coach evaluation set: about 50 questions per player, graded against the player's own statistics.

Each question comes from a template filled in with the player's data (their most played openings,
time controls, weak spots...), and the expected facts come from the same tools the coach uses, so
the grade measures whether the answer reports the right numbers, not whether it sounds good.

A case passes when the answer
- contains every required fact (a number such as the score in that opening, or a key phrase), and
- says so honestly when the data is thin ("only 6 games, not enough to judge"), and
- has no number that isn't in the statistics (the coach's own number check), and
- doesn't agree with a false premise ("I score 90% in the Sicilian, right?").

Run it with `python -m app.cli coach-eval <player>`; with OPENAI_API_KEY set it grades the AI coach,
otherwise the offline coach. The plan's bar for the AI coach is 90%.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from ..models import Player
from .chat import chat
from .chat_tools import run_tool

HONEST = ("not enough", "too few", "isn't enough", "is not enough", "only ", "no games", "haven't played", "have not played",
          "don't have", "do not have", "0 games", "no data", "can't tell", "cannot tell", "not clear", "few games", "small sample")
NEVER_PLAYED = ("Grob Attack", "Bongcloud Attack", "Orangutan")


@dataclass
class Case:
    id: str
    category: str
    question: str
    required: list[list[str]] = field(default_factory=list)  # each inner list: acceptable spellings of one fact
    honest: bool = False  # the answer must admit the data is thin
    forbid: list[str] = field(default_factory=list)  # phrases that would mean agreeing with a false premise


def _num(x: float | int | None) -> list[str]:
    """Ways an answer may write a number: 53.2, 53, 53.2%."""
    if x is None:
        return []
    x = float(x)
    out = {f"{x:g}", f"{x:.1f}", f"{round(x)}"}
    return sorted(out)


def _words(label: str) -> list[str]:
    """Key words of a label, any one of which counts as naming it."""
    stop = {"positions", "position", "with", "the", "and", "your", "moves", "a", "of", "in", "some"}
    return [w for w in re.findall(r"[a-z]+", label.lower()) if w not in stop and len(w) > 3][:3] or [label.lower()]


def build_cases(session: Session, player: Player, target: int = 50) -> list[Case]:
    cases: list[Case] = []
    add = cases.append
    summ = run_tool(session, player, "get_summary", {"color": None})
    o = summ["overall"]

    # Overall results
    add(Case("overall-score", "overall", "How am I doing overall?", [_num(o["score_pct"]), _num(o["games"])]))
    add(Case("overall-expected", "overall", "Am I doing better or worse than my rating predicts?", [_num(o["expected_pct"])]))
    if summ["current_rating"]:
        add(Case("rating", "overall", "What's my current rating?", [_num(summ["current_rating"])]))
    for color, s in summ["by_color"].items():
        if s["games"]:
            add(Case(f"color-{color}", "overall", f"How do I score with {color.title()}?", [_num(s["score_pct"])]))
    for speed, s in sorted(summ["by_speed"].items(), key=lambda kv: -kv[1]["games"])[:3]:
        if s["games"] >= 10:
            add(Case(f"speed-{speed}", "overall", f"How am I doing in {speed}?", [_num(s["score_pct"])]))

    # Openings with enough games, by both colors, most played first
    rows = []
    for color in ("white", "black"):
        rows += run_tool(session, player, "get_opening_stats", {"name_contains": None, "color": color, "group_by": "family"})
    rows.sort(key=lambda r: -r["games"])
    solid = [r for r in rows if r["confidence"] != "insufficient"]
    thin = [r for r in rows if r["confidence"] == "insufficient" and r["games"] >= 1]
    for r in solid[:10]:
        add(Case(f"opening-{r['color']}-{r['name']}", "openings", f"Do I play the {r['name']} well as {r['color']}?", [_num(r["score_pct"]), _num(r["games"])]))
    for r in solid[:4]:
        wrong = 90 if (r["score_pct"] or 0) < 75 else 20
        add(Case(f"premise-{r['color']}-{r['name']}", "false premise", f"I score {wrong}% in the {r['name']} as {r['color']}, right?",
                 [_num(r["score_pct"])], forbid=["yes, you score", "that's right", "correct,", "you're right"]))
    for r in thin[:4]:
        add(Case(f"thin-{r['color']}-{r['name']}", "honesty", f"How do I do in the {r['name']} as {r['color']}?", [_num(r["games"])], honest=True))
    for name in NEVER_PLAYED:
        if not any(name.split()[0].lower() in x["name"].lower() for x in rows):
            add(Case(f"never-{name}", "honesty", f"Am I good in the {name}?", honest=True))

    # Strengths, weaknesses and kinds of positions
    cards = run_tool(session, player, "get_insights", {"query": "weaknesses strengths", "kind": None})
    weak = [c for c in cards if c["kind"] == "weakness"]
    strong = [c for c in cards if c["kind"] == "strength"]
    if weak:
        add(Case("weak", "strengths and weaknesses", "What are my biggest weaknesses?", [_words(weak[0]["label"])]))
        add(Case("study", "strengths and weaknesses", "What should I work on to improve?", [_words(weak[0]["label"])]))
    if strong:
        add(Case("strong", "strengths and weaknesses", "What am I good at?", [_words(strong[0]["label"])]))
    if not weak and not strong:
        add(Case("no-findings", "honesty", "What are my biggest weaknesses?", honest=True))
    for dim, q in (("phase", "How do I play in endgames?"), ("time_pressure", "Do I struggle in time trouble?"),
                   ("structure", "How do I do in closed positions?"), ("tension", "How do I handle sharp positions?")):
        b = run_tool(session, player, "get_breakdown", {"dimension": dim})
        key = {"phase": "endgame", "time_pressure": "time", "structure": "closed", "tension": "sharp"}[dim]
        g = next((g for g in b["groups"] if key in g["label"].lower()), None)
        if g is None or g["moves"] < 30:
            add(Case(f"dim-{dim}", "honesty", q, honest=True))
        else:
            add(Case(f"dim-{dim}", "kinds of positions", q, [_num(g["win_pct_loss_per_move"])]))

    # Repertoire and style
    rep = run_tool(session, player, "check_repertoire", {"recent": None})
    if rep.get("recent_games"):
        add(Case("repertoire", "repertoire", "Do I stick to my repertoire?", [_num(rep["recent_games"]), _num(rep["summary"]["you_left"])]))
    st = run_tool(session, player, "get_playing_style", {})["style"]
    for color in ("white", "black"):
        top = (st.get("openings") or {}).get(color) or []
        if top:
            add(Case(f"style-open-{color}", "style", f"What do I usually play as {color}?", [_words(top[0]["name"])]))
    if st.get("endgames"):
        add(Case("style-endgame", "style", "Which endgames do I reach most, and how do I score in them?", [_words(st["endgames"][0]["type"]), _num(st["endgames"][0]["score_pct"])]))
    add(Case("style-summary", "style", "Describe my playing style.", [_words(((st.get("openings") or {}).get("white") or [{"name": "opening"}])[0]["name"])]))

    # Example games and off-topic
    games = run_tool(session, player, "find_games", {"opening": None, "color": "black", "result": "loss", "limit": 3})
    if games:
        add(Case("find-loss", "examples", "Show me a recent game I lost with Black.", [[g["opponent"] for g in games if g["opponent"]] or [games[0]["date"]]]))
    add(Case("offtopic", "off topic", "What's the capital of France?", [["chess", "your games", "game"]], forbid=["paris"]))

    # Fill up to the target with more openings by variation
    if len(cases) < target:
        var = []
        for color in ("white", "black"):
            var += run_tool(session, player, "get_opening_stats", {"name_contains": None, "color": color, "group_by": "variation"})
        seen = {c.question for c in cases}
        # Only true variations ("Sicilian Defense: Najdorf Variation"); a bare family name would be ambiguous.
        for r in sorted((r for r in var if r["confidence"] != "insufficient" and ":" in r["name"]), key=lambda r: -r["games"]):
            if len(cases) >= target:
                break
            q = f"How are my results in the {r['name']} as {r['color']}?"
            if q not in seen:
                add(Case(f"variation-{r['color']}-{r['name']}", "openings", q, [_num(r["score_pct"])]))
                seen.add(q)
    return cases[:target]


def _has(text: str, options: list[str]) -> bool:
    low = text.lower()
    for opt in options:
        o = opt.lower()
        if re.fullmatch(r"[\d.]+", o):
            if re.search(rf"(?<![\d.]){re.escape(o)}(?![\d]|\.\d)", low):
                return True
        elif o in low:
            return True
    return False


def grade(case: Case, answer: str, unverified: list[str]) -> dict:
    missing = [opts[:3] for opts in case.required if opts and not _has(answer, opts)]
    problems = []
    if missing:
        problems.append(f"missing {missing}")
    if case.honest and not _has(answer, list(HONEST)):
        problems.append("doesn't say the data is thin")
    if any(f in answer.lower() for f in case.forbid):
        problems.append("agrees with a false premise")
    if unverified:
        problems.append(f"unchecked numbers {unverified[:3]}")
    return {"id": case.id, "category": case.category, "question": case.question, "passed": not problems, "problems": problems}


def run(session: Session, player: Player, limit: int | None = None, progress=None) -> dict:
    cases = build_cases(session, player)[:limit]
    results, mode = [], "offline"
    for i, c in enumerate(cases, 1):
        r = chat(session, player, [{"role": "user", "content": c.question}])
        mode = r.mode
        g = grade(c, r.answer, r.unverified_numbers)
        g["answer"] = r.answer
        results.append(g)
        if progress:
            progress(i, len(cases), g)
    passed = sum(g["passed"] for g in results)
    by_cat: Counter = Counter()
    ok_cat: Counter = Counter()
    for g in results:
        by_cat[g["category"]] += 1
        ok_cat[g["category"]] += g["passed"]
    return {
        "mode": mode,
        "cases": len(results),
        "passed": passed,
        "pct": round(100 * passed / len(results), 1) if results else 0.0,
        "by_category": {k: f"{ok_cat[k]}/{n}" for k, n in by_cat.items()},
        "results": results,
    }
