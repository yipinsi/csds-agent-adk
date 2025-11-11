"""Callbacks for the resolutions agent."""

from typing import Any
import logging
import re
import uuid

from google.adk.agents.callback_context import CallbackContext  # type: ignore
from google.adk.tools.base_tool import BaseTool  # type: ignore
from google.adk.tools.tool_context import ToolContext  # type: ignore
from google.genai import types  # type: ignore

# ruff: noqa: E501

logger = logging.getLogger(__name__)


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

def check_if_agent_should_run(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Checks 'instructions' in session state and injects search results into system message.

    Handles multiple searches by replacing the injected section instead of appending.
    Prevents re-injection on every turn by tracking injection state.
    """
    agent_name = callback_context.agent_name
    invocation_id = callback_context.invocation_id
    current_state = callback_context.state.to_dict()

    logger.info(f'Entering agent: {agent_name} (Invocation: {invocation_id})')
    logger.debug(f'Current state keys: {list(current_state.keys())}')

    # Inject or update search instructions into system message if available
    search_instructions = current_state.get('search_instructions')
    if search_instructions and hasattr(callback_context, 'agent'):
        # Store original instructions once (before any injection)
        if 'original_agent_instruction' not in current_state:
            callback_context.state['original_agent_instruction'] = callback_context.agent.instruction
            logger.info('Stored original agent instructions')

        # Get the original (clean) instructions
        original_instructions = callback_context.state['original_agent_instruction']

        # Check if we need to update (new search or first injection)
        current_search_query = current_state.get('search_query', '')
        last_injected_query = current_state.get('last_injected_query', '')

        if current_search_query != last_injected_query:
            # New search results - inject/replace the guidance section
            logger.info(f'Injecting new search results into system instructions (query: {current_search_query})')

            # Marker for identifying and replacing the injected section
            search_section = f"""

## Retrieved Policy Guidance (from similar cases):

{search_instructions}

Use the above similar cases to guide your responses. These are real examples of how similar situations were handled, including:
- Customer requests similar to the current situation
- Policies that were applied
- Actions that were taken
- Expert reasoning and analysis

Apply the patterns and policies from these examples to help the current customer.
"""

            # Always start from original instructions and append search section
            enhanced_instructions = original_instructions + search_section

            # Update agent instructions
            callback_context.agent.instruction = enhanced_instructions

            # Track that we've injected this query
            callback_context.state['last_injected_query'] = current_search_query
            logger.info('System instructions updated with search results')
        else:
            # Same search results already injected - no action needed
            logger.debug('Search results already injected, skipping re-injection')

    # Always return None to allow the agent to run normally
    # (We've already modified the instructions above if needed)
    logger.info(f'Proceeding with agent {agent_name}')
    return None


# ===== Guardrail helpers and callbacks =====

_EMAIL_RE = re.compile(r"([a-zA-Z0-9_.+-]+)@([a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)")
_CC_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def _redact_text(value: str) -> str:
    """Redact common sensitive patterns from text output."""
    redacted = _EMAIL_RE.sub("***@***.***", value)
    redacted = _CC_RE.sub("[REDACTED_CARD]", redacted)
    redacted = _SSN_RE.sub("[REDACTED_SSN]", redacted)
    return redacted


def before_agent_guardrails(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Validate session, detect unsafe requests, optionally short-circuit.

    - Ensures a session_id exists in state; generates one if missing.
    - If state marks request unsafe (e.g., set upstream), skip agent run.
    """
    state = callback_context.state
    state_dict = state.to_dict()

    # Ensure a session id exists
    if not state_dict.get('session_id'):
        state['session_id'] = f"sess-{uuid.uuid4().hex}"

    # Basic unsafe gating via state flags or heuristic keywords
    unsafe_flag = bool(state_dict.get('unsafe_request')) or bool(
        state_dict.get('safety_violation')
    )

    # Heuristic on last user message if available in state
    last_user_message = state_dict.get('last_user_message', '') or ''
    heuristic_unsafe = bool(_CC_RE.search(last_user_message)) or bool(
        _SSN_RE.search(last_user_message)
    )

    if unsafe_flag or heuristic_unsafe:
        return types.Content(
            parts=[
                types.Part(
                    text=(
                        "Your request appears to include sensitive information or an "
                        "unsafe intent. For your security, I can't proceed. Please "
                        "remove sensitive data (e.g., card numbers, SSN) and try again."
                    )
                )
            ],
            role='model',
        )

    return None


def after_agent_guardrails(
    callback_context: CallbackContext, content: types.Content
) -> types.Content:
    """Redact sensitive info from the agent's outgoing content."""
    if not content or not getattr(content, 'parts', None):
        return content

    redacted_parts: list[types.Part] = []
    parts = content.parts or []
    for part in parts:
        if getattr(part, 'text', None):
            redacted_text = _redact_text(part.text or '')
            redacted_parts.append(types.Part(text=redacted_text))
        else:
            redacted_parts.append(part)

    return types.Content(parts=redacted_parts, role=content.role or 'model')