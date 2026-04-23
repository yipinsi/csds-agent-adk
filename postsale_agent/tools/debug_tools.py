"""Debug tools for inspecting session state in ADK web UI."""

from typing import Dict, Any
from google.adk.tools import ToolContext
import json


def debug_show_state(tool_context: ToolContext) -> Dict[str, Any]:
    """Show the current session state for debugging.

    Call this tool to see what's actually stored in memory during a session.

    Args:
        tool_context: ADK ToolContext with state

    Returns:
        Dict containing the full state structure
    """

    # ADK State doesn't support .items() - check specific keys
    state_snapshot = {}

    # Check known keys that tools should be creating
    known_keys = ["phone_lookups", "orders", "instructions", "instructions_filled"]

    for key in known_keys:
        value = tool_context.state.get(key)
        if value is not None:
            state_snapshot[key] = value

    return {
        "checked_keys": known_keys,
        "state_snapshot": state_snapshot,
        "found_keys": [k for k in known_keys if tool_context.state.get(k) is not None],
        "message": f"Checked {len(known_keys)} expected keys. Found {len(state_snapshot)} with data."
    }


def debug_show_phone_lookups(tool_context: ToolContext) -> Dict[str, Any]:
    """Show phone lookup history from state.

    Args:
        tool_context: ADK ToolContext

    Returns:
        Dict with phone lookup data
    """

    phone_lookups = tool_context.state.get("phone_lookups", {})

    return {
        "phone_lookups": phone_lookups,
        "phone_count": len(phone_lookups),
        "message": f"Found {len(phone_lookups)} phone numbers in lookup history"
    }


def debug_show_orders(tool_context: ToolContext) -> Dict[str, Any]:
    """Show orders stored in state.

    Args:
        tool_context: ADK ToolContext

    Returns:
        Dict with order data
    """

    orders = tool_context.state.get("orders", {})

    return {
        "orders": orders,
        "order_count": len(orders) if orders else 0,
        "order_ids": list(orders.keys()) if orders else [],
        "message": f"Found {len(orders) if orders else 0} orders in memory"
    }


def debug_raw_state_access(tool_context: ToolContext) -> Dict[str, Any]:
    """Test raw state access to verify ADK State API.

    Args:
        tool_context: ADK ToolContext

    Returns:
        Dict with raw state access results
    """

    # Test direct access
    phone_value = tool_context.state.get("phone_lookups")
    orders_value = tool_context.state.get("orders")

    # Try to write a test value
    tool_context.state["debug_test"] = {"test": "value"}
    test_read_back = tool_context.state.get("debug_test")

    # Get session info if available
    session_id = "unknown"
    invocation_id = "unknown"
    try:
        if hasattr(tool_context, 'invocation_context'):
            session = tool_context.invocation_context.session
            session_id = session.id if hasattr(session, 'id') else str(session)
        if hasattr(tool_context, 'invocation_id'):
            invocation_id = tool_context.invocation_id
    except Exception as e:
        session_id = f"error: {e}"

    return {
        "phone_lookups_raw": phone_value,
        "orders_raw": orders_value,
        "test_write_read": test_read_back,
        "state_type": str(type(tool_context.state)),
        "session_id": session_id,
        "invocation_id": invocation_id,
        "message": "Raw state access test completed"
    }
