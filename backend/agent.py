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

    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, api_key=api_key)


# ── Tool functions ────────────────────────────────────────────────────────────
# Each tool calls the same API functions that the HTTP endpoints use.
# The LLM never sees raw data and never does arithmetic.

def _get_db_session():
    """Open and return a database session."""
    from db import SessionLocal
    return SessionLocal()


def tool_list_facilities() -> str:
    """Return a JSON string listing all facilities with id, name, capacity."""
    from models import ParkingFacility
    session = _get_db_session()
    try:
        facilities = session.query(ParkingFacility).all()
        result = [
            {"facility_id": f.facility_id, "name": f.name, "capacity": f.capacity}
            for f in facilities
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


def tool_get_analysis(facility_id: int, start: str = None, end: str = None) -> str:
    """
    Return rates, peaks, and utilization for a facility.
    Uses max_gap=120 minutes to skip overnight gaps.
    """
    import na_engine as na
    from forecast import _to_minutes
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

        records = q.order_by(OccupancyRecord.timestamp).all()
        if len(records) < 2:
            return json.dumps({"error": "Need at least 2 readings"})

        times  = [_to_minutes(r.timestamp) for r in records]
        values = [r.occupied_spaces for r in records]

        r_list    = na.rates(times, values)
        peak_list = na.find_peaks(times, values)
        util_sm   = na.trapezoidal(times, values, max_gap=120.0)

        time_to_iso = {_to_minutes(r.timestamp): r.timestamp.isoformat()
                       for r in records}
        peak_iso = [time_to_iso.get(pt) for pt in peak_list]

        return json.dumps({
            "facility_id": facility_id,
            "num_records": len(records),
            "rates_per_minute": r_list,
            "peak_timestamps": peak_iso,
            "utilization_space_hours": round(util_sm / 60, 2),
        })
    finally:
        session.close()


def tool_get_availability(facility_id: int, at: str, as_of: str = None) -> str:
    """
    'Will I get a spot?' Check availability at a future or past time.
    at and as_of are ISO datetime strings.
    NOTE: If the forecast is a placeholder, this is stated in the reply.
    """
    import na_engine as na
    from forecast import get_forecast_function, _to_minutes
    from forecast import STATUS_LIMITED_THRESHOLD, STATUS_FULL_THRESHOLD
    from models import OccupancyRecord, ParkingFacility
    session = _get_db_session()
    try:
        facility = session.get(ParkingFacility, facility_id)
        if facility is None:
            return json.dumps({"error": f"Facility {facility_id} not found"})

        capacity = facility.capacity
        at_dt    = datetime.fromisoformat(at)

        if as_of:
            as_of_dt = datetime.fromisoformat(as_of)
        else:
            latest = (
                session.query(OccupancyRecord)
                .filter(OccupancyRecord.facility_id == facility_id)
                .order_by(OccupancyRecord.timestamp.desc())
                .first()
            )
            if latest is None:
                return json.dumps({"error": "No readings stored for this facility"})
            as_of_dt = latest.timestamp

        first = (
            session.query(OccupancyRecord)
            .filter(OccupancyRecord.facility_id == facility_id)
            .order_by(OccupancyRecord.timestamp.asc())
            .first()
        )
        if first and at_dt < first.timestamp:
            return json.dumps({"error": "at is before the first stored reading"})

        if at_dt <= as_of_dt:
            before = (
                session.query(OccupancyRecord)
                .filter(
                    OccupancyRecord.facility_id == facility_id,
                    OccupancyRecord.timestamp <= at_dt,
                )
                .order_by(OccupancyRecord.timestamp.desc())
                .first()
            )
            after = (
                session.query(OccupancyRecord)
                .filter(
                    OccupancyRecord.facility_id == facility_id,
                    OccupancyRecord.timestamp >= at_dt,
                )
                .order_by(OccupancyRecord.timestamp.asc())
                .first()
            )
            if before is None or after is None:
                return json.dumps({"error": "No readings bracket this timestamp"})

            t0 = _to_minutes(before.timestamp)
            t1 = _to_minutes(after.timestamp)
            t  = _to_minutes(at_dt)
            predicted_occ = na.interpolate(
                t0, before.occupied_spaces, t1, after.occupied_spaces, t
            )
            source = "interpolated"
        else:
            f, source = get_forecast_function(facility_id, as_of_dt, session)
            t_ahead = _to_minutes(at_dt) - _to_minutes(as_of_dt)
            predicted_occ = f(t_ahead)

        spaces_left   = capacity - predicted_occ
        fraction_left = spaces_left / capacity if capacity > 0 else 0
        if spaces_left <= 0:
            status = "likely full"
        elif fraction_left <= STATUS_LIMITED_THRESHOLD:
            status = "limited"
        else:
            status = "likely available"

        f_ttc, _ = get_forecast_function(facility_id, as_of_dt, session)
        mins_full = na.time_to_capacity(f_ttc, capacity, 0.0, 600.0)

        note = ""
        if source == "placeholder":
            note = " (PLACEHOLDER forecast: ML model not built yet)"

        return json.dumps({
            "facility_id":         facility_id,
            "at":                  at_dt.isoformat(),
            "predicted_occupancy": round(predicted_occ, 2),
            "spaces_left":         round(spaces_left, 2),
            "status":              status + note,
            "source":              source,
            "minutes_until_full":  round(mins_full, 2) if mins_full else None,
        })
    finally:
        session.close()


def tool_get_time_to_capacity(facility_id: int, as_of: str = None) -> str:
    """When will this facility be full?"""
    import na_engine as na
    from forecast import get_forecast_function
    from models import OccupancyRecord, ParkingFacility
    session = _get_db_session()
    try:
        facility = session.get(ParkingFacility, facility_id)
        if facility is None:
            return json.dumps({"error": f"Facility {facility_id} not found"})

        if as_of:
            anchor = datetime.fromisoformat(as_of)
        else:
            latest = (
                session.query(OccupancyRecord)
                .filter(OccupancyRecord.facility_id == facility_id)
                .order_by(OccupancyRecord.timestamp.desc())
                .first()
            )
            if latest is None:
                return json.dumps({"error": "No readings for this facility"})
            anchor = latest.timestamp

        f, source = get_forecast_function(facility_id, anchor, session)
        minutes = na.time_to_capacity(f, facility.capacity, 0.0, 600.0)
        return json.dumps({
            "facility_id":     facility_id,
            "as_of":           anchor.isoformat(),
            "minutes_to_full": round(minutes, 2) if minutes else None,
            "fills_note":      None if minutes else "does not fill",
            "forecast_source": source,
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
        """List all parking facilities with their id, name, and capacity."""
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
    def get_availability(facility_id: int, at: str, as_of: str = None) -> str:
        """
        Check if a parking spot is likely available.
        facility_id: integer id.
        at: ISO datetime to check (future or past).
        as_of: optional ISO datetime for 'current time' (defaults to latest reading).
        """
        return tool_get_availability(facility_id, at, as_of)

    @tool
    def get_time_to_capacity(facility_id: int, as_of: str = None) -> str:
        """
        Estimate how many minutes until this facility is full.
        facility_id: integer id.
        as_of: optional ISO datetime anchor (defaults to latest reading).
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
        "- If the forecast source is 'placeholder', tell the user clearly that "
        "  the ML model is not built yet and the answer is an estimate.\n"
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
