from typing import Optional, Dict, Any
from fastapi import Depends
from opentelemetry import trace
from opentelemetry.trace import Span
import functools
import contextvars

# Context variable to store current span info
current_span_context = contextvars.ContextVar('current_span_context', default=None)


class TracedService:
    """Base class for services with automatic tracing."""

    def __init__(self, service_name: str):
        self.service_name = service_name
        self.tracer = trace.get_tracer(f"maa.service.{service_name}")

    def _trace_method(self, method_name: str):
        """Decorator to automatically trace service methods."""

        def decorator(func):
            @functools.wraps(func)
            async def wrapper(*args, **kwargs):
                with self.tracer.start_as_current_span(f"{self.service_name}.{method_name}") as span:
                    # Store span in context for nested operations
                    token = current_span_context.set(span)
                    try:
                        result = await func(*args, **kwargs)
                        return result
                    finally:
                        current_span_context.reset(token)

            return wrapper

        return decorator

    @classmethod
    def set_attribute(cls, key: str, value: Any):
        """Set attribute on current span if one exists."""
        span = current_span_context.get()
        if span and span.is_recording():
            span.set_attribute(key, value)

    @classmethod
    def add_event(cls, name: str, attributes: Optional[Dict[str, Any]] = None):
        """Add event to current span if one exists."""
        span = current_span_context.get()
        if span and span.is_recording():
            span.add_event(name, attributes or {})


class TracedQuestionValidator(TracedService):
    """Example of a traced service for question validation."""

    def __init__(self):
        super().__init__("question_validator")

    async def validate_question(self, question: str) -> Optional[str]:
        """Validate a question with automatic tracing."""
        with self.tracer.start_as_current_span("validate_question") as span:
            span.set_attribute("question.text", question[:256])
            span.set_attribute("question.length", len(question))

            # Your existing validation logic
            from com.homedepot.magic_apron_assistant.validators.QuestionValidator import QuestionValidator
            default_response = QuestionValidator.get_response(question)

            is_valid = default_response is None
            span.set_attribute("question.is_valid", is_valid)

            if not is_valid:
                span.set_attribute("question.is_irrelevant", True)
                span.set_attribute("question.default_response", default_response[:256])

            return default_response


class TracedDataFormatter(TracedService):
    """Example of a traced service for data formatting."""

    def __init__(self):
        super().__init__("data_formatter")

    async def get_conversation_history(self, user_id: str, session_id: str) -> Dict[str, Any]:
        """Get conversation history with automatic tracing."""
        with self.tracer.start_as_current_span("get_conversation_history") as span:
            span.set_attribute("user.id", user_id if user_id else "anonymous")
            span.set_attribute("session.id", session_id if session_id else "none")

            # Your existing logic
            from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils

            convo_data = DataFormatUtils.get_convo_history(user_id)
            span.set_attribute("conversation.history_present", bool(convo_data))

            chat_history = DataFormatUtils.llm_memory(convo_data, session_id)
            span.set_attribute("conversation.history_size", len(str(chat_history)))

            return {"convo_data": convo_data, "chat_history": chat_history}


# Dependency injection functions
async def get_question_validator() -> TracedQuestionValidator:
    """Dependency to inject traced question validator."""
    return TracedQuestionValidator()


async def get_data_formatter() -> TracedDataFormatter:
    """Dependency to inject traced data formatter."""
    return TracedDataFormatter()


# Context manager for span operations
class SpanManager:
    """Context manager for cleaner span operations."""

    def __init__(self, tracer_name: str):
        self.tracer = trace.get_tracer(tracer_name)

    def span(self, name: str, attributes: Optional[Dict[str, Any]] = None):
        """Create a span context manager with optional attributes."""

        class SpanContext:
            def __init__(self, span_creator, span_name, initial_attributes):
                self.span_creator = span_creator
                self.span_name = span_name
                self.initial_attributes = initial_attributes or {}
                self.span = None

            def __enter__(self):
                self.span = self.span_creator.start_as_current_span(self.span_name).__enter__()
                for key, value in self.initial_attributes.items():
                    self.span.set_attribute(key, value)
                return self.span

            def __exit__(self, exc_type, exc_val, exc_tb):
                if self.span:
                    self.span.__exit__(exc_type, exc_val, exc_tb)

        return SpanContext(self.tracer, name, attributes)