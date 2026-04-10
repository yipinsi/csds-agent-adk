
"""Unit tests for callback functions, especially testing _invocation_context access."""

from unittest.mock import MagicMock, Mock
from google.genai import types as genai_types

from resolutions_agent.callbacks.callbacks import (
    after_agent_guardrails,
    before_agent_guardrails,
    _is_agent_or_model_event,
    _redact_text,
)


class TestIsAgentOrModelEvent:
    """Test the _is_agent_or_model_event classification function."""

    def test_user_content_role_rejected(self) -> None:
        """Test that content.role == 'user' is correctly rejected."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = 'user'
        event.author = None
        assert _is_agent_or_model_event(event) is False

    def test_user_author_name_rejected(self) -> None:
        """Test that author.name == 'user' is correctly rejected."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = None
        event.author = MagicMock()
        event.author.name = 'user'
        assert _is_agent_or_model_event(event) is False

    def test_user_author_name_uppercase_rejected(self) -> None:
        """Test that author.name case-insensitive check works for user."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = None
        event.author = MagicMock()
        event.author.name = 'USER'
        assert _is_agent_or_model_event(event) is False

    def test_model_content_role_accepted(self) -> None:
        """Test that content.role == 'model' is correctly accepted."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = 'model'
        event.author = None
        assert _is_agent_or_model_event(event) is True

    def test_assistant_content_role_accepted(self) -> None:
        """Test that content.role == 'assistant' is correctly accepted."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = 'assistant'
        event.author = None
        assert _is_agent_or_model_event(event) is True

    def test_agent_author_name_accepted(self) -> None:
        """Test that author.name containing 'agent' is accepted."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = None
        event.author = MagicMock()
        event.author.name = 'CustomerServiceAgent'
        assert _is_agent_or_model_event(event) is True

    def test_assistant_author_name_accepted(self) -> None:
        """Test that author.name containing 'assistant' is accepted."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = None
        event.author = MagicMock()
        event.author.name = 'AssistantService'
        assert _is_agent_or_model_event(event) is True

    def test_model_author_name_accepted(self) -> None:
        """Test that author.name containing 'model' is accepted."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = None
        event.author = MagicMock()
        event.author.name = 'model-responder'
        assert _is_agent_or_model_event(event) is True

    def test_agent_output_missing_content_role(self) -> None:
        """Test that agent output is detected even without content.role."""
        event = MagicMock()
        event.content = None  # Missing content entirely
        event.author = MagicMock()
        event.author.name = 'AIAgent'
        assert _is_agent_or_model_event(event) is True

    def test_non_agent_author_rejected(self) -> None:
        """Test that non-agent author names are rejected."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = None
        event.author = MagicMock()
        event.author.name = 'customer_support'
        assert _is_agent_or_model_event(event) is False

    def test_empty_author_name_with_model_role(self) -> None:
        """Test fallback to classifier when author.name is empty but role is model."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = 'model'
        event.author = MagicMock()
        event.author.name = ''  # Empty name
        assert _is_agent_or_model_event(event) is True

    def test_none_author_with_model_role(self) -> None:
        """Test that events with no author but model role are accepted."""
        event = MagicMock()
        event.content = MagicMock()
        event.content.role = 'model'
        event.author = None  # No author at all
        assert _is_agent_or_model_event(event) is True


class TestRedactText:
    """Test the text redaction utility function."""

    def test_redact_email(self) -> None:
        """Test that email addresses are redacted."""
        text = "Contact me at john.doe@example.com"
        result = _redact_text(text)
        assert "***@***.***" in result
        assert "john.doe@example.com" not in result

    def test_redact_credit_card(self) -> None:
        """Test that credit card numbers are redacted."""
        text = "My card is 4532-1234-5678-9010"
        result = _redact_text(text)
        assert "[REDACTED_CARD]" in result
        assert "4532-1234-5678-9010" not in result

    def test_redact_ssn(self) -> None:
        """Test that SSNs are redacted."""
        text = "My SSN is 123-45-6789"
        result = _redact_text(text)
        assert "[REDACTED_SSN]" in result
        assert "123-45-6789" not in result

    def test_redact_multiple_patterns(self) -> None:
        """Test that multiple sensitive patterns are redacted."""
        text = "Email: test@example.com, Card: 4532 1234 5678 9010, SSN: 123-45-6789"
        result = _redact_text(text)
        assert "***@***.***" in result
        assert "[REDACTED_CARD]" in result
        assert "[REDACTED_SSN]" in result

    def test_no_redaction_needed(self) -> None:
        """Test that text without sensitive info is unchanged."""
        text = "Hello, this is a normal message"
        result = _redact_text(text)
        assert result == text


class TestAfterAgentGuardrails:
    """Test the after_agent_guardrails callback, especially _invocation_context access."""

    def test_no_invocation_context(self) -> None:
        """Test handling when _invocation_context is missing."""
        callback_context = MagicMock()
        del callback_context._invocation_context  # Simulate missing attribute
        # Using getattr, it should return None gracefully
        assert getattr(callback_context, '_invocation_context', None) is None
        
        # The callback should return None without crashing
        result = after_agent_guardrails(callback_context)
        assert result is None

    def test_no_invocation_context_attribute(self) -> None:
        """Test when callback_context doesn't have _invocation_context at all."""
        callback_context = MagicMock(spec=[])  # Empty spec means no attributes
        result = after_agent_guardrails(callback_context)
        assert result is None

    def test_no_session(self) -> None:
        """Test handling when session is missing from invocation_context."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        invocation_context.session = None
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        assert result is None

    def test_no_events(self) -> None:
        """Test handling when events are missing from session."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        session.events = None
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        assert result is None

    def test_empty_events(self) -> None:
        """Test handling when events list is empty."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        session.events = []
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        assert result is None

    def test_no_agent_events(self) -> None:
        """Test handling when there are no agent-authored events."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        
        # Create a non-agent event
        event = MagicMock()
        event.is_final_response = False
        event.author = None
        session.events = [event]
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        assert result is None

    def test_event_without_content(self) -> None:
        """Test handling when event has no content."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        
        event = MagicMock()
        event.is_final_response = False
        event.author = MagicMock()
        event.author.name = "CustomerServiceRouter"
        event.content = None
        session.events = [event]
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        assert result is None

    def test_redaction_with_email(self) -> None:
        """Test that emails in agent output are redacted."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        
        # Create event with sensitive content
        part = MagicMock()
        part.text = "Contact us at support@example.com for help"
        
        content = MagicMock()
        content.parts = [part]
        content.role = "model"
        
        event = MagicMock()
        event.is_final_response = True
        event.content = content
        session.events = [event]
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        assert result is not None
        assert result.role == "model"
        assert result.parts is not None
        assert len(result.parts) == 1
        assert result.parts[0].text is not None
        assert "***@***.***" in result.parts[0].text
        assert "support@example.com" not in result.parts[0].text

    def test_redaction_with_credit_card(self) -> None:
        """Test that credit cards in agent output are redacted."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        
        part = MagicMock()
        part.text = "Your order was charged to card 4532-1234-5678-9010"
        
        content = MagicMock()
        content.parts = [part]
        content.role = "model"
        
        event = MagicMock()
        event.is_final_response = True
        event.content = content
        session.events = [event]
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        assert result is not None
        assert result.parts is not None
        assert result.parts[0].text is not None
        assert "[REDACTED_CARD]" in result.parts[0].text
        assert "4532-1234-5678-9010" not in result.parts[0].text

    def test_no_redaction_needed(self) -> None:
        """Test that content without sensitive info returns None."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        
        part = MagicMock()
        part.text = "Hello, how can I help you today?"
        
        content = MagicMock()
        content.parts = [part]
        content.role = "model"
        
        event = MagicMock()
        event.is_final_response = True
        event.content = content
        session.events = [event]
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        # No sensitive info, so should return None to allow original content
        assert result is None

    def test_final_response_preferred(self) -> None:
        """Test that final response is preferred over other agent events."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        
        # Create two events - one final, one not
        non_final_part = MagicMock()
        non_final_part.text = "First response with test@example.com"
        non_final_content = MagicMock()
        non_final_content.parts = [non_final_part]
        
        non_final_event = MagicMock()
        non_final_event.is_final_response = False
        non_final_event.author = MagicMock()
        non_final_event.author.name = "CustomerServiceRouter"
        non_final_event.content = non_final_content
        
        final_part = MagicMock()
        final_part.text = "Final response without sensitive info"
        final_content = MagicMock()
        final_content.parts = [final_part]
        final_content.role = "model"
        
        final_event = MagicMock()
        final_event.is_final_response = True
        final_event.content = final_content
        
        # Put non-final first - should still prefer final
        session.events = [non_final_event, final_event]
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        # Should process final event (no sensitive info, returns None)
        assert result is None

    def test_exception_handling(self) -> None:
        """Test that exceptions in callback are caught and return None."""
        callback_context = MagicMock()
        # Make getattr raise an exception
        callback_context.__getattr__ = MagicMock(side_effect=Exception("Test error"))
        
        result = after_agent_guardrails(callback_context)
        # Should return None on any exception
        assert result is None

    def test_multiple_parts(self) -> None:
        """Test handling of content with multiple parts."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        
        part1 = MagicMock()
        part1.text = "Normal text"
        
        part2 = MagicMock()
        part2.text = "Email: sensitive@example.com"
        
        part3 = MagicMock()  # Part without text attribute
        del part3.text
        
        content = MagicMock()
        content.parts = [part1, part2, part3]
        content.role = "model"
        
        event = MagicMock()
        event.is_final_response = True
        event.content = content
        session.events = [event]
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        assert result is not None
        assert result.parts is not None
        assert len(result.parts) == 3
        assert result.parts[0].text is not None
        assert result.parts[0].text == "Normal text"  # No change
        assert result.parts[1].text is not None
        assert "***@***.***" in result.parts[1].text  # Redacted
        # Part 3 should be preserved as-is (no text attribute)

    def test_agent_author_detection(self) -> None:
        """Test that agent-authored events are correctly identified."""
        callback_context = MagicMock()
        invocation_context = MagicMock()
        session = MagicMock()
        
        # Event with agent author name
        part = MagicMock()
        part.text = "test@example.com"
        content = MagicMock()
        content.parts = [part]
        content.role = "model"
        
        event = MagicMock()
        event.is_final_response = False
        event.author = MagicMock()
        event.author.name = "CustomerServiceRouter"  # Contains "agent" in lowercase check
        event.content = content
        session.events = [event]
        invocation_context.session = session
        callback_context._invocation_context = invocation_context

        result = after_agent_guardrails(callback_context)
        # Should find and redact from agent event
        assert result is not None
        assert result.parts is not None
        assert result.parts[0].text is not None
        assert "***@***.***" in result.parts[0].text


class TestBeforeAgentGuardrails:
    """Test the before_agent_guardrails callback."""

    def test_creates_session_id(self) -> None:
        """Test that session_id is created if missing."""
        callback_context = MagicMock()
        state_dict = {}
        state = MagicMock()
        state.to_dict.return_value = state_dict
        callback_context.state = state
        
        result = before_agent_guardrails(callback_context)
        assert result is None
        # Should have created a session_id
        assert 'session_id' in state_dict

    def test_unsafe_request_flag(self) -> None:
        """Test that unsafe_request flag triggers rejection."""
        callback_context = MagicMock()
        state_dict = {'unsafe_request': True, 'session_id': 'test'}
        state = MagicMock()
        state.to_dict.return_value = state_dict
        callback_context.state = state
        
        result = before_agent_guardrails(callback_context)
        assert result is not None
        assert result.role == 'model'
        assert result.parts is not None
        assert result.parts[0].text is not None
        assert "sensitive information" in result.parts[0].text.lower()

    def test_credit_card_in_message(self) -> None:
        """Test that credit card in message triggers rejection."""
        callback_context = MagicMock()
        state_dict = {
            'last_user_message': 'My card is 4532-1234-5678-9010',
            'session_id': 'test'
        }
        state = MagicMock()
        state.to_dict.return_value = state_dict
        callback_context.state = state
        
        result = before_agent_guardrails(callback_context)
        assert result is not None
        assert result.parts is not None
        assert result.parts[0].text is not None
        assert "sensitive information" in result.parts[0].text.lower()

