"""
SmartPark - LangGraph Conversational Assistant.

One agent, one graph.

The LLM:
    - Understands the user's question.
    - Selects the appropriate tool.
    - Explains the returned result.

Python:
    - Retrieves database records.
    - Runs numerical methods.
    - Runs ML forecasting.
    - Calculates parking availability.

The LLM never performs parking calculations itself.
"""

from __future__ import annotations

import json
import os

from typing import Optional

from dotenv import load_dotenv


# ============================================================
# ENVIRONMENT CONFIGURATION
# ============================================================

load_dotenv(
    dotenv_path=os.path.join(
        os.path.dirname(__file__),
        ".env",
    )
)


# ============================================================
# LLM FACTORY
# ============================================================

def _make_llm():
    """
    Create the LangChain ChatOpenAI instance.

    Supports:
        OpenAI
        OpenRouter through OPENAI_BASE_URL

    Required:
        OPENAI_API_KEY

    Optional:
        LLM_MODEL
        OPENAI_BASE_URL
        OPENAI_MAX_TOKENS
    """

    api_key = os.getenv(
        "OPENAI_API_KEY"
    )

    if not api_key:

        raise RuntimeError(
            "OPENAI_API_KEY is not set in backend/.env. "
            "Add it to use the assistant."
        )


    from langchain_openai import ChatOpenAI


    kwargs = {

        "model": os.getenv(
            "LLM_MODEL",
            "gpt-4o-mini",
        ),

        "api_key": api_key,

    }


    # Optional OpenRouter-compatible endpoint.
    base_url = os.getenv(
        "OPENAI_BASE_URL"
    )

    if base_url:

        kwargs["base_url"] = base_url


    # Optional token limit.
    max_tokens = (
        os.getenv("OPENAI_MAX_TOKENS")
        or os.getenv("max_tokens")
    )

    if max_tokens:

        try:

            kwargs["max_tokens"] = int(
                max_tokens
            )

        except ValueError as exc:

            raise RuntimeError(
                "OPENAI_MAX_TOKENS must be an integer."
            ) from exc


    return ChatOpenAI(
        **kwargs
    )


# ============================================================
# DATABASE SESSION
# ============================================================

def _get_db_session():
    """Open a SQLAlchemy database session."""

    from db import SessionLocal

    return SessionLocal()


# ============================================================
# JSON HELPERS
# ============================================================

def _json_result(value) -> str:
    """Serialize a tool result into JSON."""

    return json.dumps(
        value,
        default=str,
    )


def _error_result(exc) -> str:
    """Convert an exception into a safe JSON tool result."""

    from fastapi import HTTPException


    if isinstance(exc, HTTPException):

        return _json_result({

            "error": exc.detail,

            "status_code": exc.status_code,

        })


    return _json_result({

        "error": str(exc),

    })


# ============================================================
# TOOL 1: LIST FACILITIES
# ============================================================

def tool_list_facilities() -> str:
    """
    List available car parks.

    Returns:
        facility_id
        original UCI identifier
        friendly display name
        capacity
    """

    session = _get_db_session()

    try:

        from main import list_facilities

        result = list_facilities(
            session=session
        )

        return _json_result(
            result
        )


    except Exception as exc:

        return _error_result(exc)


    finally:

        session.close()


# ============================================================
# TOOL 2: GET OCCUPANCY
# ============================================================

def tool_get_occupancy(
    facility_id: int,
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> str:
    """
    Retrieve historical occupancy readings.

    Parameters:
        facility_id: integer database facility ID.
        start: optional ISO date or datetime.
        end: optional ISO date or datetime.
    """

    session = _get_db_session()

    try:

        from main import facility_occupancy

        result = facility_occupancy(

            facility_id=facility_id,

            start=start,

            end=end,

            session=session,

        )

        return _json_result(
            result
        )


    except Exception as exc:

        return _error_result(exc)


    finally:

        session.close()


# ============================================================
# TOOL 3: HISTORICAL ANALYSIS
# ============================================================

def tool_get_analysis(
    facility_id: int,
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> str:
    """
    Calculate historical parking analysis.

    Uses:
        First finite difference
        Peak detection
        Trapezoidal rule

    Each calendar day is analysed independently.
    """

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

        return _json_result(
            result
        )


    except Exception as exc:

        return _error_result(exc)


    finally:

        session.close()


# ============================================================
# TOOL 4: PARKING AVAILABILITY
# ============================================================

def tool_get_availability(
    facility_id: int,
    at: str,
    as_of: Optional[str] = None,
) -> str:
    """
    Estimate parking occupancy at a selected time.

    Parameters:
        facility_id:
            Integer database facility ID.

        at:
            Target ISO datetime.

        as_of:
            Optional actual recorded reading on the same date.

    Behaviour:
        Historical time:
            Uses actual occupancy or interpolation.

        Future time:
            Uses the Random Forest model, if available.

    The tool uses the same function as the REST API.
    """

    session = _get_db_session()

    try:

        from main import facility_availability

        result = facility_availability(

            facility_id=facility_id,

            at=at,

            as_of=as_of,

            session=session,

        )

        return _json_result(
            result
        )


    except Exception as exc:

        return _error_result(exc)


    finally:

        session.close()


# ============================================================
# TOOL 5: TIME UNTIL CAPACITY
# ============================================================

def tool_get_time_to_capacity(
    facility_id: int,
    as_of: Optional[str] = None,
) -> str:
    """
    Estimate how many minutes until predicted occupancy
    reaches the car park's capacity.

    Uses the forecast curve and NA Engine bisection.
    """

    session = _get_db_session()

    try:

        from main import facility_time_to_capacity

        result = facility_time_to_capacity(

            facility_id=facility_id,

            as_of=as_of,

            t_end=600.0,

            session=session,

        )

        return _json_result(
            result
        )


    except Exception as exc:

        return _error_result(exc)


    finally:

        session.close()


# ============================================================
# LANGGRAPH GRAPH
# ============================================================

def _build_graph():
    """
    Build the LangGraph StateGraph.

    Nodes:
        llm_node:
            The LLM decides whether to answer or call a tool.

        tool_node:
            Executes the requested Python tool.

    The graph continues until the LLM produces a final response.
    """

    from typing import Annotated
    from typing_extensions import TypedDict

    from langchain_core.messages import (
        SystemMessage,
        ToolMessage,
    )

    from langchain_core.tools import tool

    from langgraph.graph import (
        StateGraph,
        END,
    )

    from langgraph.graph.message import add_messages


    # --------------------------------------------------------
    # TOOL DEFINITIONS
    # --------------------------------------------------------

    @tool
    def list_facilities() -> str:
        """
        List parking facilities with friendly names,
        integer IDs and total capacities.
        """

        return tool_list_facilities()


    @tool
    def get_occupancy(
        facility_id: int,
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> str:
        """
        Get historical parking occupancy readings.

        facility_id:
            Integer ID returned by list_facilities.

        start:
            Optional starting date or ISO datetime.

        end:
            Optional ending date or ISO datetime.
        """

        return tool_get_occupancy(
            facility_id,
            start,
            end,
        )


    @tool
    def get_analysis(
        facility_id: int,
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> str:
        """
        Analyse the historical parking activity of a facility.

        Returns:
            Filling rates
            Busiest times
            Accumulated parking utilization

        Dates are analysed separately.
        """

        return tool_get_analysis(
            facility_id,
            start,
            end,
        )


    @tool
    def get_availability(
        facility_id: int,
        at: str,
        as_of: Optional[str] = None,
    ) -> str:
        """
        Estimate parking occupancy at a target datetime.

        facility_id:
            Integer ID returned by list_facilities.

        at:
            Target ISO datetime.

        as_of:
            Optional actual reading on the same date.

        Future targets use the trained ML model when available.
        """

        return tool_get_availability(
            facility_id,
            at,
            as_of,
        )


    @tool
    def get_time_to_capacity(
        facility_id: int,
        as_of: Optional[str] = None,
    ) -> str:
        """
        Estimate the time until predicted occupancy
        reaches facility capacity.

        facility_id:
            Integer database facility ID.

        as_of:
            Optional actual recorded anchor datetime.
        """

        return tool_get_time_to_capacity(
            facility_id,
            as_of,
        )


    # --------------------------------------------------------
    # TOOL REGISTRY
    # --------------------------------------------------------

    tools = [

        list_facilities,

        get_occupancy,

        get_analysis,

        get_availability,

        get_time_to_capacity,

    ]


    tool_map = {
        selected_tool.name: selected_tool
        for selected_tool in tools
    }


    # Bind tools to the LLM.
    llm = _make_llm().bind_tools(
        tools
    )


    # --------------------------------------------------------
    # GRAPH STATE
    # --------------------------------------------------------

    class State(TypedDict):

        messages: Annotated[
            list,
            add_messages,
        ]


    # --------------------------------------------------------
    # SYSTEM PROMPT
    # --------------------------------------------------------

    SYSTEM_PROMPT = (

        "You are the SmartPark assistant. You help users understand "
        "historical parking activity and occupancy forecasts.\n"

        "Rules:\n"

        "- Always use the provided tools for parking values and calculations.\n"

        "- Never perform numerical calculations yourself.\n"

        "- The Birmingham dataset contains historical records from 2016. "
        "It is not live parking data.\n"

        "- Never claim that SmartPark knows current real-world parking availability.\n"

        "- Future predictions are historical-data-based simulations made "
        "from an actual same-day anchor reading.\n"

        "- Never combine readings from different calendar dates.\n"

        "- Supported operating hours are 08:00 to 16:30.\n"

        "- Clearly distinguish observed readings, interpolation, ML model "
        "predictions and placeholder predictions.\n"

        "- If source is 'placeholder', explain that the trained ML model "
        "was not used for that result.\n"

        "- Use the friendly car park names returned by list_facilities.\n"

        "- Be concise, clear and factual."

    )


    # --------------------------------------------------------
    # LLM NODE
    # --------------------------------------------------------

    def llm_node(state: State):
        """Invoke the LLM with the current conversation."""

        messages = state["messages"]


        has_system_message = any(
            getattr(message, "type", None) == "system"
            for message in messages
        )


        if not has_system_message:

            messages = [
                SystemMessage(
                    content=SYSTEM_PROMPT
                )
            ] + messages


        response = llm.invoke(
            messages
        )


        return {
            "messages": [response]
        }


    # --------------------------------------------------------
    # TOOL NODE
    # --------------------------------------------------------

    def tool_node(state: State):
        """Execute the tools requested by the LLM."""

        last_message = state["messages"][-1]

        results = []


        for call in last_message.tool_calls:

            selected_tool = tool_map.get(
                call["name"]
            )


            if selected_tool is None:

                output = _json_result({
                    "error": f"Unknown tool: {call['name']}"
                })

            else:

                try:

                    output = selected_tool.invoke(
                        call["args"]
                    )

                except Exception as exc:

                    output = _error_result(
                        exc
                    )


            results.append(

                ToolMessage(

                    content=str(output),

                    tool_call_id=call["id"],

                )

            )


        return {
            "messages": results
        }


    # --------------------------------------------------------
    # GRAPH ROUTING
    # --------------------------------------------------------

    def should_continue(state: State):
        """Route to tool execution when the LLM requests a tool."""

        last_message = state["messages"][-1]

        if getattr(
            last_message,
            "tool_calls",
            None,
        ):

            return "tool_node"


        return END


    # --------------------------------------------------------
    # BUILD GRAPH
    # --------------------------------------------------------

    graph = StateGraph(State)

    graph.add_node(
        "llm_node",
        llm_node,
    )

    graph.add_node(
        "tool_node",
        tool_node,
    )


    graph.set_entry_point(
        "llm_node"
    )


    graph.add_conditional_edges(
        "llm_node",
        should_continue,
    )


    graph.add_edge(
        "tool_node",
        "llm_node",
    )


    return graph.compile()


# ============================================================
# PUBLIC ENTRY POINT
# ============================================================

def run_agent(user_message: str) -> str:
    """
    Run SmartPark's assistant.

    Parameters:
        user_message: User's question.

    Returns:
        Final LLM response as a string.

    Raises:
        RuntimeError if OPENAI_API_KEY is missing.
    """

    if (
        not isinstance(user_message, str)
        or not user_message.strip()
    ):

        raise ValueError(
            "Message cannot be empty."
        )


    from langchain_core.messages import HumanMessage


    graph = _build_graph()


    state = graph.invoke({

        "messages": [

            HumanMessage(
                content=user_message
            )

        ]

    })


    final_message = state["messages"][-1]

    content = getattr(
        final_message,
        "content",
        "",
    )


    if isinstance(content, str):
        return content


    return str(content)