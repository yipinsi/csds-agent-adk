import logging
from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from opentelemetry import trace
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException, InternalServerError
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.metrics.MetricsCollector import MetricsCollector
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncTaskManager import AsyncTaskManager

logger = logging.getLogger(__name__)

# Get a tracer for exception handlers
tracer = TracingUtils.get_tracer("maa.exception_handlers")


class GlobalExceptionHandlers:
    @staticmethod
    def register_exception_handlers(app: FastAPI):
        """Register all global exception handlers with the FastAPI app."""

        # Rate limiting exception handler
        @app.exception_handler(RateLimitExceeded)
        async def handle_rate_limit_exceeded(request: Request, exc: RateLimitExceeded):
            # Create a span for this exception handling
            with tracer.start_as_current_span("exception.rate_limit") as span:
                logger.warning(f"Rate limit exceeded for {request.url.path}")

                # Set span attributes
                span.set_attribute("http.status_code", 429)
                span.set_attribute("http.path", request.url.path)
                span.set_attribute("exception.type", type(exc).__name__)
                span.set_status(trace.StatusCode.ERROR, "Rate limit exceeded")

                # Record 4xx metric
                attributes = {
                    "path": request.url.path,
                    "error_type": type(exc).__name__,
                    "status_code": 429,
                    "environment": ConfigurationManagerUtils.environment_details,
                    "project": ConfigurationManagerUtils.project_name
                }
                AsyncTaskManager.run_background(MetricsCollector.record_4xx_error_count_metrics, attributes)
                request_data = getattr(exc, 'request_data', {})
                error_response = ExceptionHandlingUtils.generate_error_response(request_data, exc)
                return JSONResponse(
                    status_code=429,
                    content=error_response
                )

        @app.exception_handler(MagicApronException)
        async def handle_magic_apron_exception(request: Request, exc: MagicApronException):
            # Create a span for this exception handling
            with tracer.start_as_current_span("exception.magic_apron") as span:
                logger.warning(
                    f"MagicApronException caught: Code={exc.error_code}, Status={exc.status_code}, Path={request.url.path}, Message='{exc.message}', Exception={exc.exception_name}"
                )

                # Set span attributes
                span.set_attribute("http.status_code", exc.status_code)
                span.set_attribute("http.path", request.url.path)
                span.set_attribute("exception.type", type(exc).__name__)
                span.set_attribute("exception.error_code", exc.error_code)
                span.set_attribute("exception.message", exc.message)
                span.set_status(trace.StatusCode.ERROR, exc.message)

                # Record metrics based on status code
                attributes = {
                    "path": request.url.path,
                    "error_type": type(exc).__name__,
                    "error_code": exc.error_code,
                    "environment": ConfigurationManagerUtils.environment_details,
                    "project": ConfigurationManagerUtils.project_name
                }
                if 400 <= exc.status_code < 500:
                    AsyncTaskManager.run_background(MetricsCollector.record_4xx_error_count_metrics, attributes)
                elif 500 <= exc.status_code < 600 or exc.is_custom_error:  # Count custom 580s as 5xx
                    AsyncTaskManager.run_background(MetricsCollector.record_5xx_error_count_metrics, attributes)

                # Use request data from the exception if available
                request_data = getattr(exc, 'request_data', {})

                # Use ExceptionHandlingUtils to generate a consistent error response format
                error_response = ExceptionHandlingUtils.generate_error_response(request_data, exc)
                return JSONResponse(
                    status_code=exc.status_code,
                    content=error_response
                )

        @app.exception_handler(HTTPException)
        async def handle_fastapi_http_exception(request: Request, exc: HTTPException):
            """Handles standard FastAPI HTTPExceptions."""
            logger.warning(
                f"HTTPException caught: Status={exc.status_code}, Path={request.url.path}, Detail='{exc.detail}'"
            )
            # Record metrics based on status code
            attributes = {
                "path": request.url.path,
                "error_type": type(exc).__name__,
                "status_code": exc.status_code,
                "environment": ConfigurationManagerUtils.environment_details,
                "project": ConfigurationManagerUtils.project_name
            }
            if 400 <= exc.status_code < 500:
                AsyncTaskManager.run_background(MetricsCollector.record_4xx_error_count_metrics, attributes)
            elif 500 <= exc.status_code < 600:
                AsyncTaskManager.run_background(MetricsCollector.record_5xx_error_count_metrics, attributes)

            # Get request data. Rely on the endpoint attaching it.
            request_data = getattr(exc, 'request_data', {})

            error_response = ExceptionHandlingUtils.generate_error_response(request_data, exc)

            return JSONResponse(
                status_code=exc.status_code,
                content=error_response
            )

        @app.exception_handler(RequestValidationError)
        async def handle_validation_error(request: Request, exc: RequestValidationError):
            # Create a span for this exception handling
            with tracer.start_as_current_span("exception.validation") as span:
                logger.error(f"Validation Error: {exc.errors()}", exc_info=False)

                # Set span attributes
                span.set_attribute("http.status_code", 422)
                span.set_attribute("http.path", request.url.path)
                span.set_attribute("exception.type", "RequestValidationError")
                # Add the validation errors as attributes for debugging
                for i, error in enumerate(exc.errors()[:5]):  # Limit to first 5 errors
                    span.set_attribute(f"exception.validation_error.{i}.loc", str(error.get('loc', [])))
                    span.set_attribute(f"exception.validation_error.{i}.msg", error.get('msg', ''))
                span.set_status(trace.StatusCode.ERROR, "Validation Error")

                # Record 4xx metric
                attributes = {
                    "path": request.url.path,
                    "error_type": type(exc).__name__,
                    "status_code": 422,
                    "environment": ConfigurationManagerUtils.environment_details,
                    "project": ConfigurationManagerUtils.project_name
                }
                AsyncTaskManager.run_background(MetricsCollector.record_4xx_error_count_metrics, attributes)

                # Try getting data attached by the endpoint or read it directly
                request_data = getattr(exc, 'request_data', {})
                if not request_data:
                    try:
                        request_data = await request.json()
                        logger.debug("Successfully read request body in validation error handler as fallback.")
                    except Exception as e:
                        logger.warning(f"Could not read request body in validation error handler as fallback: {e}")
                        request_data = {}

                error_response = ExceptionHandlingUtils.generate_error_response(request_data, exc)

                return JSONResponse(
                    status_code=422,
                    content=error_response
                )

        @app.exception_handler(Exception)
        async def handle_generic_exception(request: Request, exc: Exception):
            # Create a span for this exception handling
            with tracer.start_as_current_span("exception.generic") as span:
                logger.exception(f"Unhandled exception caught: {str(exc)}", exc_info=True)

                # Set span attributes
                span.set_attribute("http.path", request.url.path)
                span.set_attribute("exception.type", type(exc).__name__)
                span.set_attribute("exception.message", str(exc))
                span.record_exception(exc)
                span.set_status(trace.StatusCode.ERROR, str(exc))

                # Wrap the unexpected exception into our InternalServerError
                if not isinstance(exc, InternalServerError):
                    maa_exc = InternalServerError(original_exception=exc)
                else:
                    maa_exc = exc

                # Get request data if attached or try direct read
                request_data = getattr(exc, 'request_data', {})
                if not request_data:
                    try:
                        request_data = await request.json()
                        logger.debug("Successfully read request body in generic exception handler as fallback.")
                    except Exception as e:
                        logger.warning(f"Could not read request body in generic exception handler as fallback: {e}")
                        request_data = {}

                # Record 5xx metric using the wrapped exception's details
                attributes = {
                    "path": request.url.path,
                    "error_type": type(exc).__name__,
                    "error_code": maa_exc.error_code,
                    "environment": ConfigurationManagerUtils.environment_details,
                    "project": ConfigurationManagerUtils.project_name
                }
                AsyncTaskManager.run_background(MetricsCollector.record_5xx_error_count_metrics, attributes)

                # Use ExceptionHandlingUtils to format response
                error_response = ExceptionHandlingUtils.generate_error_response(request_data, maa_exc)

                return JSONResponse(
                    status_code=maa_exc.status_code,
                    content=error_response
                )

        logger.info("All global exception handlers registered successfully with tracing")