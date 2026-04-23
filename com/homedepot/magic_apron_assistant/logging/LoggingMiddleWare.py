import uuid
import logging
import json
import time
from datetime import datetime, timezone
import contextvars
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncTaskManager import AsyncTaskManager
from com.homedepot.magic_apron_assistant.metrics.MetricsCollector import MetricsCollector
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

# Create a thread-local context variable for traceId
trace_id_var = contextvars.ContextVar("traceId", default="UNKNOWN_TRACE_ID")

# Get metrics collector instance (singleton)
metrics_collector = MetricsCollector(service_name="magic-apron-assistant")

class LoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()

        # Read request body only once and store it
        body = await request.body()
        request_size = len(body) if body else 0
        # Store body for reuse
        request._body = body

        # Extract mcvisId as traceId using already read body
        trace_id = self._extract_trace_id_from_body(body)
        trace_id += f"|{RequestContext.get_request_id()}" if RequestContext.get_request_id() else ""

        # Store traceId in thread-local storage
        trace_id_var.set(trace_id)
        # Create base attributes for middleware metrics
        attributes = {
            "path": request.url.path,
            "environment": ConfigurationManagerUtils.environment_details or "dev",
            "project": ConfigurationManagerUtils.project_name or "hd-srch-dev",
            "region": ConfigurationManagerUtils.region or "us-central1"
        }

        # Record HTTP request count metrics asynchronously
        # This uses the new middleware-specific counter
        AsyncTaskManager.run_background(
            metrics_collector.record_request_count_metrics,
            attributes
        )

        # Process the request and response
        try:
            # Use the stored body by creating a new request with the same scope
            response: Response = await call_next(request)

            # Calculate processing time
            process_time = time.time() - start_time
            response_time_ms = round(process_time * 1000)
            response.headers["X-Process-Time"] = str(response_time_ms)

            # Record response status metrics asynchronously
            status_code = response.status_code
            status_attributes = {**attributes, "status": str(status_code)}

            if 200 <= status_code < 300:
                AsyncTaskManager.run_background(
                    metrics_collector.record_2xx_count_metrics,
                    status_attributes
                )
            elif 400 <= status_code < 500:
                AsyncTaskManager.run_background(
                    metrics_collector.record_4xx_error_count_metrics,
                    status_attributes
                )
            elif 500 <= status_code < 600:
                AsyncTaskManager.run_background(
                    metrics_collector.record_5xx_error_count_metrics,
                    status_attributes
                )

            # Record latency metrics asynchronously
            latency_attributes = {**attributes, "status": str(status_code)}
            AsyncTaskManager.run_background(
                metrics_collector.record_latency_metrics,
                response_time_ms,
                latency_attributes
            )

        except Exception as e:
            # If an exception occurs during processing, record it as a 5xx error
            process_time = time.time() - start_time
            response_time_ms = round(process_time * 1000)

            # Record error metrics asynchronously
            error_attributes = {**attributes, "error": str(type(e).__name__)}
            AsyncTaskManager.run_background(
                metrics_collector.record_5xx_error_count_metrics,
                error_attributes
            )

            AsyncTaskManager.run_background(
                metrics_collector.record_latency_metrics,
                response_time_ms,
                {**attributes, "error": "true"}
            )

            # Re-raise the original exception
            raise e

        # Access log setup
        access_logger = logging.getLogger("uvicorn.access")
        extra = {'custom_middleware_log': True}

        maa_traffic_type = RequestContext.get_traffic_type() or "-"

        client_addr = request.client.host if request.client else "-"
        request_line = f"'{request.method} {request.url.path} HTTP/1.1' {maa_traffic_type}"

        dt = datetime.now(timezone.utc)
        formatted_time = dt.strftime('%d/%b/%Y:%H:%M:%S +0000')

        # Log format includes request byte size
        log_message = f"{client_addr} - - - [{formatted_time}] {request_line} {response.status_code} {request_size} {response_time_ms}"
        access_logger.info(log_message, extra=extra)

        return response

    @staticmethod
    def _extract_trace_id_from_body(body):
        """Extract mcvisId from already-read request body."""
        try:
            # as this is only to get the mcvisid for traceid logging, we can ignore/replace utf-8 errors
            request_data = json.loads(body.decode('utf-8', errors='replace')) if body else {}
            mcvis_id = request_data.get("userContext", {}).get("userIdentities", {}).get("mcvisId", "")
            return mcvis_id if mcvis_id else f"uuid-{uuid.uuid4()}"
        except Exception as e:
            logging.getLogger("uvicorn.access").error(f"Error extracting traceId: {str(e)}")
            return f"uuid-{uuid.uuid4()}"

    @staticmethod
    async def extract_trace_id(request: Request) -> str:
        """
        Legacy method to maintain compatibility with existing code.
        Extracts mcvisId from request payload; generate UUID if absent.
        """
        # Check if body is already read
        if hasattr(request, '_body'):
            body = request._body
        else:
            body = await request.body()
            request._body = body  # Store for reuse

        try:
            request_data = json.loads(body.decode('utf-8')) if body else {}
            mcvis_id = request_data.get("userContext", {}).get("userIdentities", {}).get("mcvisId", "")
            return mcvis_id if mcvis_id else f"uuid-{uuid.uuid4()}"
        except Exception as e:
            logging.getLogger("uvicorn.access").error(f"Error extracting traceId: {str(e)}")
            return f"uuid-{uuid.uuid4()}"
