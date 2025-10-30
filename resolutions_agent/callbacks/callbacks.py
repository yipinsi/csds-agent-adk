"""Callbacks for the resolutions agent."""

from typing import Any

from google.adk.agents.callback_context import CallbackContext  # type: ignore
from google.adk.tools.base_tool import BaseTool  # type: ignore
from google.adk.tools.tool_context import ToolContext  # type: ignore
from google.genai import types  # type: ignore
import re
import uuid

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

def check_if_agent_should_run(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Checks 'instructions' in session state."""
    agent_name = callback_context.agent_name
    invocation_id = callback_context.invocation_id
    current_state = callback_context.state.to_dict()

    print(f'\n[Callback] Entering agent: {agent_name} (Inv: {invocation_id})')
    print(f'[Callback] Current State: {current_state}')

    # Check the condition in session state dictionary
    if current_state.get('instructions', False):
        print(f'[Callback] Instructions filled : Skipping agent {agent_name}.')
        # Return Content to skip the agent's run
        return types.Content(
            parts=[
                types.Part(
                    text=f'Agent {agent_name} skipped by before_agent_callback due to state.'
                )
            ],
            role='model',  # Assign model role to the overriding response
        )
    else:
        print(
            f'[Callback] State condition not met: Proceeding with agent {agent_name}.'
        )
        # Return None to allow the LlmAgent's normal execution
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