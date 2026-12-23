import json

import httpx
import pytest

from app.config import settings
from app.services import chat as chat_svc
from app.services.chat import llm_chat, offline_chat, unverified_numbers
from app.services.chat_tools import run_tool, search_insights


@pytest.fixture()
def player(session, loaded):
    from app.services.insights import rebuild_insights

    rebuild_insights(session, loaded)
    return loaded


def test_search_understands_abbreviations(session, player):
    hits = search_insights(session, player, "do I play the QGD well?")
    assert hits[0]["key"] == "opening:white:Queen's Gambit Declined"


def test_offline_answer_for_an_opening(session, player):
    r = offline_chat(session, player, [{"role": "user", "content": "Do I play the Queen's Gambit well?"}])
    assert r.mode == "offline"
    assert "34.7%" in r.answer and "50.5%" in r.answer and "98 games" in r.answer
    assert "clearly below" in r.answer
    assert r.citations  # example games to open
    assert not unverified_numbers(r.answer, [run_tool(session, player, "get_opening_stats", {"name_contains": "Queen's Gambit", "color": None, "group_by": "family"}), search_insights(session, player, "closed center time pressure", "weakness")])


def test_offline_strengths_and_weaknesses(session, player):
    r = offline_chat(session, player, [{"role": "user", "content": "What should I work on?"}])
    assert "Closed center" in r.answer and "Clearest weaknesses" in r.answer
    assert "structure:closed" in r.insights_used


def test_number_check():
    sources = [{"score_pct": 34.7, "games": 98, "ci95": [-24.6, -6.2]}]
    assert unverified_numbers("You score 34.7% over 98 games (range -24.6 to -6.2).", sources) == []
    assert unverified_numbers("You score 41.3% in 98 games.", sources) == ["41.3"]
    assert unverified_numbers("Move 7 in 2025 was bad.", sources) == []


def _resp(output):
    return httpx.Response(200, json={"id": "resp_x", "output": output})


def test_llm_loop_runs_tools_and_rejects_invented_numbers(session, player):
    """Scripted OpenAI: call a tool, then answer with a made-up number, then answer correctly."""
    bodies = []
    script = [
        _resp([{"type": "reasoning", "id": "rs_1", "summary": []},
               {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "get_opening_stats",
                "arguments": json.dumps({"name_contains": "Queen's Gambit", "color": "white", "group_by": "family"})}]),
        _resp([{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "You score 41.3% in the QGD."}]}]),
        _resp([{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "You score 34.7% against an expected 50.5% over 98 games."}]}]),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return script[len(bodies) - 1]

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.openai.com/v1")
    r = llm_chat(session, player, [{"role": "user", "content": "Do I play the QGD well?"}], client=client)
    assert r.mode == "llm" and r.answer.startswith("You score 34.7%") and r.unverified_numbers == []
    assert len(bodies) == 3
    # Tool output and the reasoning item were sent back to the model.
    second_input = bodies[1]["input"]
    assert any(i.get("type") == "reasoning" for i in second_input if isinstance(i, dict))
    out = next(i for i in second_input if isinstance(i, dict) and i.get("type") == "function_call_output")
    assert out["call_id"] == "call_1" and "34.7" in out["output"]
    # The rewrite request names the invented number.
    assert "41.3" in bodies[2]["input"][-1]["content"]
    assert bodies[0]["tools"][0]["strict"] is True


def test_chat_endpoint_offline(client, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", None)
    assert client.get("/chat/status").json()["llm_enabled"] is False
    r = client.post("/players/testplayer/chat", json={"messages": [{"role": "user", "content": "How do I do in the Sicilian?"}]})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "offline" and "Sicilian Defense as black" in body["answer"]
    assert body["citations"] and body["citations"][0]["game_id"] > 0


def test_chat_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "chat_daily_limit", 1)
    monkeypatch.setattr(chat_svc, "_usage", chat_svc.defaultdict(int))
    msg = {"messages": [{"role": "user", "content": "hi"}]}
    assert client.post("/players/testplayer/chat", json=msg).status_code == 200
    assert client.post("/players/testplayer/chat", json=msg).status_code == 429


def test_favorite_opening_is_answered_with_openings(session, loaded):
    from app.services.chat import offline_chat
    r = offline_chat(session, loaded, [{"role": "user", "content": "what's my favorite opening"}])
    assert r.answer.startswith("As white you play the ") and "As black you play the " in r.answer and not r.unverified_numbers
