import functools
import time
import json
import logging
from typing import Optional, Dict, Any, Callable
from fastapi import Request
from opentelemetry import trace
from opentelemetry.trace import StatusCode
from opentelemetry import context as otel_context

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext

logger = logging.getLogger(__name__)


class EndpointTracing:
    """
    Decorator factory for adding tracing to FastAPI endpoints without cluttering the code.
    """

    @staticmethod
    def trace_endpoint(
            operation_name: str,
            extract_attributes: Optional[Callable[[Request, Dict[str, Any]], Dict[str, Any]]] = None
    ):
        """
        Decorator that adds tracing to an endpoint.

        Args:
            operation_name: Name for the operation span (e.g., "retrieve_details")
            extract_attributes: Optional function to extract custom attributes from request/response
        """

        def decorator(func):
            @functools.wraps(func)
            async def wrapper(request: Request, *args, **kwargs):
                tracer = trace.get_tracer("maa.endpoint")

                with tracer.start_as_current_span(f"endpoint.{operation_name}") as span:
                    start_time = time.time()

                    # Set basic endpoint info
                    span.set_attribute("endpoint.name", func.__name__)
                    span.set_attribute("endpoint.operation", operation_name)
                    span.set_attribute("endpoint.requestId", RequestContext.get_request_id())
                    span.set_attribute("endpoint.maa_variant_name", RequestContext.get_maa_variant_name())
                    span.set_attribute("endpoint.maa_version", ConfigurationManagerUtils.get_version())

                    # Extract model name from kwargs if present
                    if "model_name" in kwargs:
                        span.set_attribute("endpoint.model", kwargs["model_name"])

                    try:
                        # Get request body if available
                        body_data = None
                        if hasattr(request.state, "body"):
                            try:
                                body_data = json.loads(request.state.body.decode())

                            except Exception as e:
                                logger.warning(f"Could not parse request body: {e}")

                        # Call the actual endpoint
                        response = await func(request, *args, **kwargs)

                        # Extract custom attributes if function provided
                        if extract_attributes and body_data:
                            try:
                                custom_attrs = extract_attributes(request, body_data, response)
                                for key, value in custom_attrs.items():
                                    span.set_attribute(key, value)
                            except Exception as e:
                                logger.warning(f"Error extracting custom attributes: {e}")

                        # Record success
                        span.set_attribute("endpoint.success", True)
                        span.set_status(StatusCode.OK)

                        return response

                    except Exception as e:
                        # Record error
                        span.record_exception(e)
                        span.set_status(StatusCode.ERROR, str(e))
                        span.set_attribute("endpoint.success", False)
                        span.set_attribute("error.type", type(e).__name__)
                        raise

                    finally:
                        # Record duration
                        duration_ms = (time.time() - start_time) * 1000
                        span.set_attribute("endpoint.duration_ms", duration_ms)

            return wrapper

        return decorator

    @staticmethod
    def trace_background_task(operation_name: str):
        """
        Decorator for background tasks that maintains trace context.
        """

        def decorator(func):
            @functools.wraps(func)
            async def wrapper(*args, **kwargs):
                # Context should be passed as first argument
                if args and hasattr(args[0], '__class__') and args[0].__class__.__name__ == 'Context':
                    parent_context = args[0]
                    # Remove context from args for the actual function
                    args = args[1:]
                else:
                    parent_context = otel_context.get_current()

                tracer = trace.get_tracer("maa.background")

                with tracer.start_as_current_span(
                        f"background.{operation_name}",
                        context=parent_context
                ) as span:
                    try:
                        result = await func(*args, **kwargs)
                        span.set_status(StatusCode.OK)
                        return result
                    except Exception as e:
                        span.record_exception(e)
                        span.set_status(StatusCode.ERROR, str(e))
                        raise

            return wrapper

        return decorator