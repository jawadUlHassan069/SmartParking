"""
SmartPark - Agent tests

Two groups:
  1. Tool functions (test_tool_*) — skipped until data is loaded, because
     they query the database. Remove the skip once load_data.py has been run.
  2. LangGraph graph tests — run always, using a mocked LLM (no API key needed).
"""

import json
import os
import pytest
from datetime import datetime
from unittest.mock import MagicMock


# ══════════════════════════════════════════════════════════════════════════════
# GROUP 1: Tool function tests (need a populated database)
# ══════════════════════════════════════════════════════════════════════════════

pytestmark_data = pytest.mark.skip(
    reason="Tool tests require loaded data. Run 'python load_data.py' first."
)


@pytestmark_data
def test_tool_list_facilities():
    from agent import tool_list_facilities
    result = json.loads(tool_list_facilities())
    assert isinstance(result, list)


@pytestmark_data
def test_tool_get_occupancy():
    from agent import tool_get_occupancy
    result = json.loads(tool_get_occupancy(1))
    assert "records" in result or "error" in result


@pytestmark_data
def test_tool_get_analysis():
    from agent import tool_get_analysis
    result = json.loads(tool_get_analysis(1))
    assert "rates_per_minute" in result or "error" in result


# ══════════════════════════════════════════════════════════════════════════════
# GROUP 2: LangGraph graph tests — mocked LLM, no DB, no API key needed
# ══════════════════════════════════════════════════════════════════════════════

def test_graph_no_tool_call(monkeypatch):
    """
    When the LLM returns a plain message with no tool calls,
    the graph ends immediately and returns that message.
    The LLM is called exactly once.
    """
    from langchain_core.messages import AIMessage
    import agent

    fake_llm = MagicMock()
    fake_llm.bind_tools.return_value = fake_llm
    fake_llm.invoke.return_value = AIMessage(content="Hello from mock LLM")

    monkeypatch.setattr(agent, "_make_llm", lambda: fake_llm)

    reply = agent.run_agent("Hello")
    assert reply == "Hello from mock LLM"
    assert fake_llm.invoke.call_count == 1


def test_graph_missing_api_key(monkeypatch):
    """
    run_agent raises RuntimeError when OPENAI_API_KEY is not set.
    /chat must catch this and return 503, not crash.
    """
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    import agent
    # Restore the real _make_llm so it checks the env var.
    monkeypatch.setattr(agent, "_make_llm", agent._make_llm.__wrapped__
                        if hasattr(agent._make_llm, "__wrapped__")
                        else agent._make_llm)

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        agent.run_agent("test")


def test_chat_endpoint_returns_503_without_key(monkeypatch):
    """
    POST /chat returns 503 (not 500) when OPENAI_API_KEY is missing.
    """
    from fastapi.testclient import TestClient
    from main import app
    import agent
    from unittest.mock import patch

    def raise_runtime(*a, **kw):
        raise RuntimeError("OPENAI_API_KEY is not set in backend/.env.")

    monkeypatch.setattr(agent, "run_agent", raise_runtime)

    # Suppress startup DB creation during test.
    with patch("db.create_all_tables", return_value=None):
        with TestClient(app) as c:
            r = c.post("/chat", json={"message": "hello"})

    assert r.status_code == 503
    assert "error" in r.json()
