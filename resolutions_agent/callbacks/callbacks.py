"""Callbacks for the resolutions agent."""

from typing import Any
import logging
import re
import uuid
from datetime import datetime

from google.adk.agents.callback_context import CallbackContext  # type: ignore
from google.adk.models.llm_request import LlmRequest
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

def inject_datetime_once_per_session(callback_context: CallbackContext, llm_request: LlmRequest):
    """Inject date ONCE per session, not per turn."""
    if 'date_injected' not in callback_context.state:
        current_date = datetime.now().strftime("%Y-%m-%d")
        # Add to LAST user message in the current request, not the base instruction
        if llm_request.contents and llm_request.contents[-1].role == "user":
            llm_request.contents[-1].parts[0].text += f"\n\nCurrent date: {current_date}"
        callback_context.state['date_injected'] = True
    return None  # Allow normal execution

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

    # Get agent reference and store original instructions once
    agent = getattr(callback_context, 'agent', None)
    if agent:
        # Store original instructions once (before any injection)
        if 'original_agent_instruction' not in current_state:
            agent_instruction = getattr(agent, 'instruction', '')
            callback_context.state['original_agent_instruction'] = agent_instruction
            logger.info('Stored original agent instructions')

        # Get the original (clean) instructions
        original_instructions = callback_context.state['original_agent_instruction']

        # Inject search instructions if available
        agent_instructions = original_instructions
        search_instructions = current_state.get('search_instructions')
        if search_instructions:
            current_search_query = current_state.get('search_query', '')
            last_injected_query = current_state.get('last_injected_query', '')

            if current_search_query != last_injected_query:
                # New search results - inject/replace the guidance section
                logger.info(f'Injecting new search results into system instructions (query: {current_search_query})')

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
                agent_instructions += search_section

                # Track that we've injected this query
                callback_context.state['last_injected_query'] = current_search_query
                logger.info('System instructions updated with search results')

        # Update agent instructions
        if hasattr(agent, 'instruction'):
            agent.instruction = agent_instructions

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


def _is_agent_or_model_event(event: Any) -> bool:
    """Return True when an event clearly represents agent/model output."""
    content = getattr(event, 'content', None)
    content_role = (getattr(content, 'role', '') or '').lower()

    author_name = ''
    author = getattr(event, 'author', None)
    if author is not None:
        author_name = (getattr(author, 'name', '') or '').lower()

    # Reject user-authored/role events explicitly.
    if content_role == 'user' or author_name == 'user':
        return False

    if content_role in {'model', 'assistant'}:
        return True

    return any(
        token in author_name for token in ('agent', 'assistant', 'model')
    )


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
                # type: ignore[call-arg] - text parameter exists but linter doesn't recognize it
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


def after_model_usage_logger(
    callback_context: CallbackContext,
    llm_response,
) -> None:
    """Log usage metadata immediately after model response."""
    if hasattr(llm_response, 'usage_metadata') and llm_response.usage_metadata:
        usage = llm_response.usage_metadata
        prompt_tokens = getattr(usage, 'prompt_token_count', 0)
        candidates_tokens = getattr(usage, 'candidates_token_count', 0)
        total_tokens = getattr(usage, 'total_token_count', 0)

        cached_tokens = getattr(usage, 'cached_content_token_count', 0) or 0
        hit_pct = (cached_tokens / prompt_tokens * 100) if prompt_tokens and cached_tokens else 0

        logger.info(
            f"Model Response Usage | Prompt: {prompt_tokens}, "
            f"Candidates: {candidates_tokens}, Total: {total_tokens}"
        )
        if cached_tokens:
            logger.info(
                f"CACHE HIT | cached={cached_tokens} prompt={prompt_tokens} "
                f"hit_pct={hit_pct:.1f}%"
            )
    else:
        logger.warning(f"No usage_metadata in model response. Response type: {type(llm_response)}")


def after_agent_guardrails(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Redact sensitive info from the agent's outgoing content.

    Extracts agent output from session events and redacts sensitive information.
    Only returns redacted Content if changes occurred; otherwise returns None.
    """
    try:
        # Extract agent output from session events
        # Try private API first (_invocation_context), fallback to public API (invocation_context)
        # Using getattr() defensively to handle ADK API changes gracefully
        invocation_context = getattr(callback_context, '_invocation_context', None) or getattr(
            callback_context, 'invocation_context', None
        )
        if not invocation_context:
            logger.debug('No invocation context found, skipping redaction')
            return None

        session = getattr(invocation_context, 'session', None)
        if not session:
            logger.debug('No session found, skipping redaction')
            return None

        events = getattr(session, 'events', None)
        if not events:
            logger.debug('No events found, skipping redaction')
            return None

        # Find the final response or most recent agent text response
        last_matching_event = None
        target_event = None

        for event in events:
            # Check for final response first (preferred), but only if it is
            # clearly agent/model-authored output.
            if getattr(
                event, 'is_final_response', False
            ) and _is_agent_or_model_event(event):
                target_event = event
                break
            # Track most recent agent/model event with text parts,
            # regardless of author name.
            if _is_agent_or_model_event(event) and hasattr(
                event, 'content'
            ) and getattr(event.content, 'parts', None):
                text_parts = [
                    p for p in event.content.parts if getattr(p, 'text', None)
                ]
                if text_parts:
                    last_matching_event = event

        # Use final response if found, otherwise use last matching event
        selected_event = target_event or last_matching_event
        if not selected_event:
            logger.debug('No agent output event found, skipping redaction')
            return None

        content = getattr(selected_event, 'content', None)
        if not content or not getattr(content, 'parts', None):
            logger.debug('No content parts found, skipping redaction')
            return None

        # Redact sensitive information
        parts = content.parts or []
        redacted_parts: list[types.Part] = []
        has_changes = False

        for part in parts:
            if getattr(part, 'text', None):
                original_text = part.text or ''
                redacted_text = _redact_text(original_text)
                if redacted_text != original_text:
                    has_changes = True
                # type: ignore[call-arg] - text parameter exists but linter doesn't recognize it
                redacted_parts.append(types.Part(text=redacted_text))
            else:
                redacted_parts.append(part)

        # Only return redacted content if changes were made
        if has_changes:
            return types.Content(
                parts=redacted_parts,
                role=getattr(content, 'role', None) or 'model'
            )
        else:
            # No redaction needed, return None to allow original content
            return None

    except Exception as e:
        # If redaction fails, return None to preserve agent flow
        logger.warning(f'Error during redaction: {e}, continuing without redaction')
        return None