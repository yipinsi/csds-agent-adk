import functools
import time
import json
import logging
import os
from typing import Any, Callable, TypeVar, Awaitable, Dict, Optional, Union

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.context import attach, get_current, detach, context

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)

# Type variables for the decorator
F = TypeVar('F', bound=Callable[..., Any])
AF = TypeVar('AF', bound=Callable[..., Awaitable[Any]])


class TracingUtils:
    """Utilities for implementing custom tracing throughout the application."""

    # Cache service name to avoid repeated lookups
    _service_name = None

    @classmethod
    def get_service_name(cls):
        """Get the service name for consistent labeling of traces."""
        if cls._service_name is None:
            if os.getenv("ENV") == "LOCAL":
                env = os.getenv("ENV")
            else:
                env = ConfigurationManagerUtils.environment_details
            cls._service_name = f"magic-apron-assistant-{env}"
        return cls._service_name

    @staticmethod
    def get_tracer(name="magic_apron_assistant"):
        """Get a tracer for manual span creation."""
        return trace.get_tracer(name)

    @classmethod
    def add_service_attributes(cls, span):
        """Add standard service attributes to a span."""
        # Add service info to every span
        span.set_attribute("service.name", cls.get_service_name())

        # Add environment info if available
        if os.getenv("ENV") == "LOCAL":
            env = os.getenv("ENV")
        else:
            env = ConfigurationManagerUtils.environment_details
        span.set_attribute("service.environment", env)

        return span

    @staticmethod
    def traced_process(span_name: str = "app.process"):
        """
        Decorator to trace business logic processes with detailed attributes.

        Creates a span that records:
        - Process name (from function name)
        - Process result preview
        - Latency
        - Any errors that occur

        Args:
            span_name: The name to give the span

        Example:
            @TracingUtils.traced_process("app.process.user_intent")
            async def process_user_intent(question):
                # Implementation
        """

        def decorator(func: AF) -> AF:
            @functools.wraps(func)
            async def wrapper(*args, **kwargs):
                # Get tracer
                tracer = TracingUtils.get_tracer()

                with tracer.start_as_current_span(span_name) as span:

                    try:
                        # Set process name
                        span.set_attribute("app.process.name", func.__name__)

                        # Record timing
                        start_time = time.time()
                        result = await func(*args, **kwargs)
                        latency_ms = (time.time() - start_time) * 1000
                        span.set_attribute("app.process.latency_ms", latency_ms)

                        # Record result preview if possible
                        """
                        # TODO - add feature swtich to support adding verbose attributes later 
                        if result is not None:
                            try:
                                result_str = str(result)
                                result_bytes = result_str.encode('utf-8')
                                span.set_attribute("app.process.output.size_bytes", len(result_bytes))
                                span.set_attribute("app.process.output.preview", result_str[:256])
                            except Exception:
                                # Skip if we can't stringify the result
                                pass
                        """

                        return result
                    except Exception as e:
                        span.record_exception(e)
                        span.set_status(StatusCode.ERROR, str(e))
                        raise

            return wrapper

        return decorator

