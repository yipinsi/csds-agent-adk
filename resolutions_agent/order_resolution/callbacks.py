"""Callbacks for the resolutions agent."""

from google.adk.agents.callback_context import CallbackContext
from google.genai import types
from utils import read_instructions_from_file

# ruff: noqa: E501


# NOTE: This callback is no longer used with the new router agent architecture
# The router agent handles all routing internally without complex state management

def check_if_agent_should_run(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Legacy callback - no longer used with router agent pattern."""
    # Always allow execution for individual agents if they're called directly
    return None