import logging
import json
from fastapi.exceptions import RequestValidationError
from com.homedepot.magic_apron_assistant.exceptions.base import InternalServerError
from com.homedepot.magic_apron_assistant.exceptions.http import BadRequestError
from fastapi.responses import JSONResponse
from fastapi import APIRouter, Request
from pydantic import ValidationError
import asyncio
from opentelemetry import trace
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestProcessingUtils import RequestProcessingUtils
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.metrics.EndpointTracing import EndpointTracing
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.database_utils.BigQueryUtils import BigQueryUtils
from com.homedepot.magic_apron_assistant.metrics.MetricsCollector import MetricsCollector
from com.homedepot.magic_apron_assistant.metrics.TraceAwareBackgroundTasks import (
    TraceAwareBackgroundTasks)
import time
from fastapi.responses import JSONResponse
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncTaskManager import AsyncTaskManager
from com.homedepot.magic_apron_assistant.validators.FeedbackDetailsInput import FeedbackDetailsInput
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.metrics.TracedDependencies import (
    SpanManager
)

feedback_resource_router = APIRouter(prefix="/magic-apron-assistant")
span_manager = SpanManager("maa.endpoint")
# Initialize logger, BigQuery utils, and metrics collector
logger = logging.getLogger(__name__)
metrics_collector = MetricsCollector()

@EndpointTracing.trace_endpoint("submit-feedback")
@feedback_resource_router.post("/submit-feedback")
async def submit_feedback(
    request: Request,
    background_tasks: TraceAwareBackgroundTasks,
):
    start_time = time.time()
    data = None
    validated_input_data = None  # Initialize

    try:
        # Read request body
        data = await handle_request(request)

        # Validate feedback input (correct model)
        try:
            validated_input_data = FeedbackDetailsInput(**data)
        except ValidationError as e:
            logger.error(f"Input validation failed: {e.errors()}")
            e.request_data = data
            raise e
        # Extract context
        page_type = (
                validated_input_data.pageContext.pageType
                if validated_input_data.pageContext
                else "NA"
            )
        device_type = (
                validated_input_data.userContext.deviceType
                if validated_input_data.userContext
                else "NA"
            )
        # Get model name
        model_name = await RehubConfigOrchestrator.get_value_from_config_service(
            Constants.DEFAULT_MODEL_NAME
        )
        customer_type=RequestProcessingUtils.extract_customer_type_from_header(request)
        RequestContext.set_model_name(model_name)
        RequestContext.set_customer_type(customer_type)


        context_attributes = {
            "endpoint": "/submit-feedback",
            "path": request.url.path,
            "page_type": page_type,
            "device_type": device_type,
            "model": model_name,
            "environment": ConfigurationManagerUtils.environment_details or "dev",
            "project": ConfigurationManagerUtils.project_name or "hd-srch-dev",
            "region": ConfigurationManagerUtils.region or "us-central1",
            "customer_type":customer_type
        }

        AsyncTaskManager.run_background(
            metrics_collector.record_request_context, context_attributes
        )

        # Extract request-scoped values explicitly
        request_id = RequestContext.get_request_id()
        request_context=RequestContext.get_context()
        # Fire-and-forget background logging
        background_tasks.add_task(
            async_log_feedback,
            validated_input_data.model_dump(),
            model_name,
            request_id,
            start_time,
            context_attributes,
            request_context,
        )


        # Immediate response to UI
        return JSONResponse(content={"message": "Feedback submitted successfully."},media_type="application/json")


    except ValidationError as e:
        e.request_data = data
        logger.error(f"Feedback validation failed: {e.errors()}", exc_info=True)
        raise RequestValidationError(errors=e.errors(), body=request) from e

    except MagicApronException as e:
        e.request_data = data
        logger.error(
            "MAA exception in FeedbackDetailsResource %s: %s",
            type(e).__name__,
            str(e),
        )
        raise e
    except Exception as e:
        e.request_data = data
        logger.error(ExceptionHandlingUtils.format_traceback(e, f"Unexpected exception in FeedbackDetailsResource:"))
        raise e
    finally:
        latency_ms = (time.time() - start_time) * 1000
        try:
            feedback_summary = validated_input_data.feedbackSummary if validated_input_data else None
            logger.info(
                f"maa-feedback-request-metrics-analytics: user_question: {validated_input_data.questionContext.userQuestion}|"
                f"mcvisid: {validated_input_data.userContext.userIdentities.mcvisId}| "
                f"request_id: {RequestContext.get_request_id()}|"
                f"maa_variant_name: {RequestContext.get_maa_variant_name()}|"
                f"maa_version: {ConfigurationManagerUtils.get_version()}|"
                f"feedback_type: {feedback_summary.feedbackType if feedback_summary else 'N/A'}|"
                f"feedback_aspects: {feedback_summary.feedbackAspects if feedback_summary else 'N/A'}|"
                f"feedback_source: {feedback_summary.feedbackSource if feedback_summary else 'N/A'}|"
                f"response_time: {latency_ms}ms"
            )
        except Exception:
            logger.error(
                f"Request received for /submit-feedback|  maa-feedback-request-metrics-analytics: | Total time: {latency_ms:.2f} ms"
            )

async def async_log_feedback(
    validated_input_data: dict,
    model_name: str,
    request_id: str,
    start_time: float,
    context_attributes: dict,
    request_context: dict,
):
    tracer = trace.get_tracer("maa.background")
    try:
        with tracer.start_as_current_span("background.log_operations") as span:
            latency_ms = (time.time() - start_time) * 1000
            span.set_attribute("latency_ms", latency_ms)


            log_results = await asyncio.gather(BigQueryUtils.log_user_feedback_details(
                validated_input_data=validated_input_data,
                model_name=model_name,
                request_id=request_id,
                request_context=request_context
                ),
                metrics_collector.record_task_latency(latency_ms, context_attributes),
                return_exceptions=True)


        errors_encountered = False
        for i, result in enumerate(log_results):
            if isinstance(result, Exception):
                errors_encountered = True
                task_name = ["BigQuery feedback logging", "Metrics"][i]
                logger.error(f"Error during async logging task '{task_name}': {type(result).__name__} - {result}")

        if not errors_encountered:
            logger.info("Feedback Async logging completed successfully in background task.")
        else:
            logger.warning(f"Feedback Async logging completed with errors.")

    except MagicApronException as e:
        # Log specific MAA errors from formatting before gather
        logger.exception(
            f"MAA Error during Feedback async logging setup: {type(e).__name__} - {e.message}",
            exc_info=False
        )
    except Exception as e:
        # Log unexpected errors during setup before gather
        logger.exception(
            "Unexpected exception during Feedback async logging setup",
            e,
            exc_info=False
        )

async def handle_request(request: Request) -> dict:
    """Parse request body with error handling and UTF-8 validation."""
    try:
        valid_utf8 = False
        # Get the raw body bytes
        body_bytes = await request.body()

        # Try strict decoding first
        try:
            body_text = body_bytes.decode("utf-8")
            valid_utf8 = True
        except UnicodeDecodeError:
            # If that fails, decode with replacement
            body_text = body_bytes.decode("utf-8", errors="replace")
            valid_utf8 = False

        # Log if replacements were made
        if not valid_utf8:
            # Count how many replacement characters were inserted
            replacement_count = body_text.count("�")
            # Log the count / payload for basic metric and debugging
            logger.error(
                f"request body invalid utf-8 invalid chars replaced count: {replacement_count} | raw_invalid_request_body: {truncate_for_logging(body_text)}"
            )

        # Parse JSON
        try:
            data = json.loads(body_text)
            return data
        except json.JSONDecodeError as e:
            # Log the payload for debugging purposes
            logger.error(
                f"Invalid JSON payload: {e} | (possibly truncated): {truncate_for_logging(body_text)}"
            )
            raise BadRequestError(f"Invalid JSON format in request body: {e}") from e

    except Exception as e:
        logger.error(
            f"Unexpected error processing request: | {ExceptionHandlingUtils.format_traceback(e)}"
        )
        raise InternalServerError("Server error processing request") from e
def truncate_for_logging(text: str, max_length: int = 1024) -> str:
    """Truncate text for logging with consistent length logic."""
    if len(text) <= max_length:
        return text
    return text[:max_length] + "... [truncated]"



