"""Callbacks for the resolutions agent."""

from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

# ruff: noqa: E501


def add_instructions_callback(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    tool_response: dict,
) -> None:
    """Callback to handle the response from the tool."""
    tool_context.state['instructions'] = tool_response
    if 'instructions_filled' not in tool_context.state:
        # Initialize instructions_filled to False if not already set
        # This ensures the state is ready for the agent's run
        tool_context.state['instructions_filled'] = False

# NOTE: This callback is no longer used with the new router agent architecture
# The router agent handles intent classification internally without complex state management

def check_if_agent_should_run(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Legacy callback - no longer used with router agent pattern."""
    # Always allow execution for individual agents if they're called directly
    return None
