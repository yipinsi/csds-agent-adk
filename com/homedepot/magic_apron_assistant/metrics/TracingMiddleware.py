import json
import time
import logging
from datetime import datetime, timezone
from typing import Callable
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp
from opentelemetry import trace
from opentelemetry.trace import StatusCode
import uuid

from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestProcessingUtils import RequestProcessingUtils

logger = logging.getLogger(__name__)


class OpenTelemetryTracingMiddleware(BaseHTTPMiddleware):
    """
    Middleware that automatically creates spans for HTTP requests and adds
    standard attributes without cluttering endpoint code.
    """

    def __init__(self, app: ASGIApp):
        super().__init__(app)
        self.tracer = trace.get_tracer("maa.middleware")
        self.excluded_paths = {
            "/health",
            "/metrics",
            "/magic-apron-assistant/admin/health"
        }

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip tracing for health checks and metrics
        if request.url.path in self.excluded_paths:
            return await call_next(request)

        # Start main request span
        with self.tracer.start_as_current_span(
                f"http.request.{request.method}.{request.url.path}"
        ) as span:
            start_time = time.time()

            # Set standard HTTP attributes
            span.set_attribute("http.method", request.method)
            span.set_attribute("http.url", str(request.url))
            span.set_attribute("http.path", request.url.path)
            span.set_attribute("http.scheme", request.url.scheme)
            span.set_attribute("http.host", request.url.hostname)

            # Set request headers
            span.set_attribute("http.user_agent", request.headers.get("user-agent", ""))

            # Extract and set LangSmith distributed tracing context
            self._extract_and_set_langsmith_context(request, span)

            # Try to capture request body and extract context
            body_bytes = None
            try:
                # Store body for later use in endpoint
                body_bytes = await request.body()
                request.state.body = body_bytes
                span.set_attribute("http.request.body.size_bytes", len(body_bytes))

                # Add preview if JSON
                try:
                    body_text = body_bytes.decode('utf-8', errors='replace')
                    if request.headers.get("content-type", "").startswith("application/json"):
                        span.set_attribute("http.request.body.preview", body_text[:256])
                        self._extract_and_set_request_context(body_bytes, span)
                except Exception as e:
                    logger.debug(f"Could not parse request body: {e}")

            except Exception as e:
                logger.warning(f"Could not read request body: {e}")

            # Process request
            response = None
            try:
                response = await call_next(request)

                # Set response attributes
                span.set_attribute("http.status_code", response.status_code)
                span.set_attribute("http.status_class", f"{response.status_code // 100}xx")

                # Track response size if available
                if hasattr(response, "body"):
                    span.set_attribute("http.response.body.size_bytes", len(response.body))

                # Set span status based on HTTP status
                if response.status_code >= 400:
                    span.set_status(
                        StatusCode.ERROR,
                        f"HTTP {response.status_code}"
                    )
                else:
                    span.set_status(StatusCode.OK)

                return response

            except Exception as e:
                # Record exception
                span.record_exception(e)
                span.set_status(StatusCode.ERROR, str(e))
                span.set_attribute("error.type", type(e).__name__)
                raise

            finally:
                # Always record duration
                duration_ms = (time.time() - start_time) * 1000
                span.set_attribute("http.duration_ms", duration_ms)

                # Add custom attributes from request state if set by endpoint
                if hasattr(request.state, "trace_attributes"):
                    for key, value in request.state.trace_attributes.items():
                        span.set_attribute(key, value)

    def _extract_and_set_langsmith_context(self, request: Request, span) -> None:
        """
        Extract LangSmith distributed tracing headers and add to span.

        Inbound headers (from upstream LangSmith-native callers):
        - x-langsmith-parent-run-id: The parent's run_id we should link to
        - langsmith-trace: JSON blob with run_id (fallback)
        - x-eval-run-id: Associates trace with an evaluation run
        """
        # Extract parent run ID
        parent_run_id = request.headers.get("x-langsmith-parent-run-id")
        project_name = None

        # Try JSON header as fallback using LangSmith native SDK header
        if not parent_run_id or not project_name:
            langsmith_trace = request.headers.get("langsmith-trace")
            if langsmith_trace:
                try:
                    trace_data = json.loads(langsmith_trace)
                    if "run_id" in trace_data:
                        parent_run_id = trace_data["run_id"]
                    if "project_name" in trace_data:
                        project_name = trace_data["project_name"]
                    logger.info(f"Extracted LangSmith trace context: parent_run_id={parent_run_id}, project_name={project_name}")
                except (json.JSONDecodeError, TypeError) as e:
                    logger.debug(f"Could not parse langsmith-trace header: {e}")

        if parent_run_id:
            span.set_attribute("langsmith.span.parent_id", parent_run_id)

        if project_name:
            span.set_attribute("langsmith.span.project_name", project_name)

        # Extract eval run ID (for associating with evaluation runs)
        eval_run_id = request.headers.get("X-Eval-Run-Id")
        if eval_run_id:
            span.set_attribute("langsmith.metadata.eval_run_id", eval_run_id)

    def _extract_and_set_request_context(self, body_bytes: bytes, span) -> None:
        """
        Parses the request body and extracts session_id, mcvisId (user_id), 
        and deviceType, adding them as span attributes.
        """
        try:
            if not body_bytes:
                return

            # Decode and Parse
            body_str = body_bytes.decode('utf-8', errors='replace')
            payload = json.loads(body_str)

            user_context = payload.get("userContext", {})
            user_identities = user_context.get("userIdentities", {})

            # Extract Session ID
            session_id = user_context.get("sessionId")
            if session_id:
                span.set_attribute("langsmith.metadata.session_id", session_id)
            else:
                # Fallback if missing in JSON
                fallback_session_id = f"fallback-{uuid.uuid4()}"
                span.set_attribute("langsmith.metadata.session_id", fallback_session_id)

            # Extract MCVIS ID (user ID)
            mcvis_id = user_identities.get("mcvisId")
            if mcvis_id:
                span.set_attribute("langsmith.metadata.user_id", mcvis_id)
            else:
                span.set_attribute("langsmith.metadata.user_id", "anonymous")

            # Extract Device Type
            device_type = user_context.get("deviceType")
            if device_type:
                span.set_attribute("langsmith.metadata.device_type", device_type)
            else:
                span.set_attribute("langsmith.metadata.device_type", "default")
            
            request_timestamp = datetime.now(timezone.utc).isoformat()
            span.set_attribute("langsmith.span.request_timestamp", request_timestamp)
            
            page_context = payload.get("pageContext", {})
            page_type = page_context.get("pageType", "NA")
            span.set_attribute("langsmith.metadata.page_type", page_type)

        except json.JSONDecodeError:
            logger.error("Failed to decode JSON body in tracing middleware")
        except Exception as e:
            logger.error(f"Error extracting context from body: {e}")