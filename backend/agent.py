"""
SmartPark - LangGraph conversational agent

One agent, one graph. The LLM picks a tool; plain Python runs it; the LLM
writes the answer. The LLM never does arithmetic itself.

Tools the agent can call:
  list_facilities      - return all car parks
  get_occupancy        - recent readings for a facility
  get_analysis         - rates, peaks, utilization
  get_availability     - "will I get a spot?" answer
  get_time_to_capacity - when will it be full?

Environment variables (read from backend/.env):
  OPENAI_API_KEY  - required; /chat returns 503 if missing
  LLM_MODEL       - optional; defaults to gpt-4o-mini

Usage:
  from agent import run_agent
  reply = run_agent("Is car park BHMBCCMKT01 filling up?")
"""

import json
import os
from datetime import datetime

from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

# ── LLM factory ──────────────────────────────────────────────────────────────
# All OpenAI-specific code is in this one function.
# To switch providers, replace only this function.

def _make_llm():
    """
    Create and return a LangChain ChatOpenAI instance.
    Raises RuntimeError if OPENAI_API_KEY is not set.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set in backend/.env. "
            "Add it to use the assistant."
        )
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")

    # Optional custom API endpoint. Leave empty for OpenAI; set it to
    # https://openrouter.ai/api/v1 to use an OpenRouter key (then LLM_MODEL
    # must be an OpenRouter model name such as openai/gpt-4o-mini).
    base_url = os.getenv("OPENAI_BASE_URL") or None
    max_tokens = os.getenv("max_tokens") or None

    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, api_key=api_key, base_url=base_url,max_tokens=max_tokens)


# ── Tool functions ────────────────────────────────────────────────────────────
# Each tool calls the same API functions that the HTTP endpoints use.
# The LLM never sees raw data and never does arithmetic.

def _get_db_session():
    """Open and return a database session."""
    from db import SessionLocal
    return SessionLocal()


def tool_list_facilities() -> str:
    """Return facilities with friendly labels, ids and capacities."""

    from models import ParkingFacility

    session = _get_db_session()

    try:
        facilities = (
            session.query(ParkingFacility)
            .order_by(ParkingFacility.name)
            .all()
        )

        result = [
            {
                "facility_id": facility.facility_id,
                "display_name": f"Car Park {index:02d}",
                "capacity": facility.capacity,
            }
            for index, facility in enumerate(facilities, start=1)
        ]

        return json.dumps(result)

    finally:
        session.close()


def tool_get_occupancy(facility_id: int, start: str = None, end: str = None) -> str:
    """
    Return recent occupancy records for a facility.
    start and end are optional ISO datetime strings.
    """
    from models import OccupancyRecord, ParkingFacility
    session = _get_db_session()
    try:
        facility = session.get(ParkingFacility, facility_id)
        if facility is None:
            return json.dumps({"error": f"Facility {facility_id} not found"})

        q = session.query(OccupancyRecord).filter(
            OccupancyRecord.facility_id == facility_id
        )
        if start:
            q = q.filter(OccupancyRecord.timestamp >= datetime.fromisoformat(start))
        if end:
            q = q.filter(OccupancyRecord.timestamp <= datetime.fromisoformat(end))

        records = q.order_by(OccupancyRecord.timestamp.desc()).limit(20).all()
        return json.dumps({
            "facility_id": facility_id,
            "capacity": facility.capacity,
            "records": [
                {"timestamp": r.timestamp.isoformat(),
                 "occupied_spaces": r.occupied_spaces}
                for r in reversed(records)
            ],
        })
    finally:
        session.close()

def tool_get_analysis(
    facility_id: int,
    start: str = None,
    end: str = None
) -> str:

    """Use the API's same-day analysis implementation."""

    from fastapi import HTTPException

    session = _get_db_session()

    try:

        from main import facility_analysis

        result = facility_analysis(
            facility_id=facility_id,
            start=start,
            end=end,
            max_gap=120.0,
            session=session,
        )

        return json.dumps(result)

    except HTTPException as exc:

        return json.dumps({
            "error": exc.detail
        })

    except ValueError as exc:

        return json.dumps({
            "error": str(exc)
        })

    finally:
        session.close()


def tool_get_availability(
    facility_id: int,
    at: str,
    as_of: str = None
) -> str:

    """Check occupancy using readings from the same calendar day."""

    from fastapi import HTTPException

    session = _get_db_session()

    try:

        from main import facility_availability

        result = facility_availability(
            facility_id=facility_id,
            at=at,
            as_of=as_of,
            session=session,
        )

        return json.dumps(result)

    except HTTPException as exc:

        return json.dumps({
            "error": exc.detail
        })

    except ValueError as exc:

        return json.dumps({
            "error": str(exc)
        })

    finally:
        session.close()


def tool_get_time_to_capacity(
    facility_id: int,
    as_of: str = None
) -> str:

    """Estimate time to full without crossing the daily closing time."""

    from fastapi import HTTPException

    session = _get_db_session()

    try:

        from main import facility_time_to_capacity

        result = facility_time_to_capacity(
            facility_id=facility_id,
            as_of=as_of,
            t_end=600.0,
            session=session,
        )

        return json.dumps(result)

    except HTTPException as exc:

        return json.dumps({
            "error": exc.detail
        })

    except ValueError as exc:

        return json.dumps({
            "error": str(exc)
        })

    finally:
        session.close()


# ── LangGraph agent ───────────────────────────────────────────────────────────

def _build_graph():
    """
    Build and return the LangGraph StateGraph.

    The graph has two nodes:
      llm_node  - calls the LLM with the current messages; if it returns a
                  tool_call, we route to tool_node; otherwise we finish.
      tool_node - runs the requested tool function and appends the result
                  as a ToolMessage.

    The LLM receives a list of tool schemas so it knows what it can call.
    """
    from langgraph.graph import StateGraph, END
    from langgraph.graph.message import add_messages
    from langchain_core.messages import SystemMessage, ToolMessage
    from langchain_core.tools import tool
    from typing import Annotated
    from typing_extensions import TypedDict

    # ── Define tools as LangChain @tool functions ─────────────────────────────
    # Each wraps one of the tool_ functions above.

    @tool
    def list_facilities() -> str:
        """List parking facilities with friendly labels, IDs and capacities."""
        return tool_list_facilities()

    @tool
    def get_occupancy(facility_id: int, start: str = None, end: str = None) -> str:
        """
        Get recent occupancy readings for a facility.
        facility_id: integer id. start, end: optional ISO datetime strings.
        """
        return tool_get_occupancy(facility_id, start, end)

    @tool
    def get_analysis(facility_id: int, start: str = None, end: str = None) -> str:
        """
        Get rates of change, peak times, and accumulated utilization for a facility.
        facility_id: integer id. start, end: optional ISO datetime strings.
        """
        return tool_get_analysis(facility_id, start, end)

    @tool
    def get_availability(
    facility_id: int,
    at: str,
    as_of: str = None
    ) -> str:
        """
        Check whether parking spaces are likely available.

        facility_id: integer facility ID.
        at: target ISO datetime between 08:00 and 16:30.
        as_of: optional actual reading timestamp on the same date.
        Never combine readings from different dates.
        """
        return tool_get_availability(facility_id, at, as_of)


    @tool
    def get_time_to_capacity(
    facility_id: int,
    as_of: str = None
    ) -> str:
        """
        Estimate minutes until the car park reaches capacity.

        facility_id: integer facility ID.
        as_of: optional known reading timestamp.
        The calculation cannot continue beyond 16:30.
        """
        return tool_get_time_to_capacity(facility_id, as_of)

    tools = [
        list_facilities,
        get_occupancy,
        get_analysis,
        get_availability,
        get_time_to_capacity,
    ]

    # Map tool name -> callable so tool_node can dispatch by name.
    tool_map = {t.name: t for t in tools}

    llm = _make_llm().bind_tools(tools)

    # ── State definition ──────────────────────────────────────────────────────
    # The graph state is just a list of messages.
    # add_messages is a reducer: appends new messages instead of replacing.
    class State(TypedDict):
        messages: Annotated[list, add_messages]

    SYSTEM_PROMPT = (
    "You are SmartPark assistant. You help users understand parking "
    "occupancy using numerical methods.\n"
    "Rules:\n"
    "- Always use the provided tools to get numbers. Never compute yourself.\n"
    "- If the forecast source is 'placeholder', clearly tell the user "
    "that this is a straight-line estimate, not the trained model.\n"
    "- Forecasts are estimates. If full_level is below 1, 'full' in that "
    "result means that share of capacity or more, so say 'nearly full'.\n"
    "- The dataset contains historical daytime readings, not live data.\n"
    "- Never combine readings from different calendar days.\n"
    "- Stay within the documented 08:00 to 16:30 operating window.\n"
    "- Use friendly Car Park labels returned by list_facilities.\n"
    "- Be concise and factual."
    )

    # ── Graph nodes ───────────────────────────────────────────────────────────

    def llm_node(state: State):
        """Call the LLM. Prepend the system message on first call."""
        messages = state["messages"]
        if not any(hasattr(m, "type") and m.type == "system" for m in messages):
            messages = [SystemMessage(content=SYSTEM_PROMPT)] + messages
        response = llm.invoke(messages)
        return {"messages": [response]}

    def tool_node(state: State):
        """Run every tool call in the last LLM message and return results."""
        last = state["messages"][-1]
        results = []
        for call in last.tool_calls:
            fn   = tool_map[call["name"]]
            args = call["args"]
            out  = fn.invoke(args)
            results.append(
                ToolMessage(content=str(out), tool_call_id=call["id"])
            )
        return {"messages": results}

    def should_continue(state: State):
        """Route: if the last message has tool calls, go to tool_node; else END."""
        last = state["messages"][-1]
        if hasattr(last, "tool_calls") and last.tool_calls:
            return "tool_node"
        return END

    # ── Build the graph ───────────────────────────────────────────────────────
    graph = StateGraph(State)
    graph.add_node("llm_node",  llm_node)
    graph.add_node("tool_node", tool_node)
    graph.set_entry_point("llm_node")
    graph.add_conditional_edges("llm_node", should_continue)
    graph.add_edge("tool_node", "llm_node")

    return graph.compile()


# ── Public entry point ────────────────────────────────────────────────────────

def run_agent(user_message: str) -> str:
    """
    Run the agent with a single user message and return its text reply.
    Raises RuntimeError if OPENAI_API_KEY is not set.
    """
    from langchain_core.messages import HumanMessage

    app = _build_graph()
    state = app.invoke({"messages": [HumanMessage(content=user_message)]})
    # The last message is the LLM's final reply.
    return state["messages"][-1].content
