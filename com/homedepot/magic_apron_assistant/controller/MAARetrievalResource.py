import asyncio
import json
import logging
import time
from typing import Any
from fastapi import APIRouter, Depends, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from langchain_core.tracers.langchain import wait_for_all_tracers
from opentelemetry import trace
from pydantic import ValidationError
from com.homedepot.magic_apron_assistant.utils.database_utils.CloudStorageUtils import CloudStorageUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RateLimiter import limiter


from com.homedepot.magic_apron_assistant.services.RouterAgentService import RouterAgentService
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.exceptions.base import InternalServerError
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.exceptions.http import BadRequestError
from com.homedepot.magic_apron_assistant.metrics.EndpointTracing import EndpointTracing
from com.homedepot.magic_apron_assistant.metrics.MetricsCollector import MetricsCollector
from com.homedepot.magic_apron_assistant.metrics.TraceAwareBackgroundTasks import TraceAwareBackgroundTasks
from com.homedepot.magic_apron_assistant.metrics.TracedDependencies import (
    TracedQuestionValidator,
    TracedDataFormatter,
    get_question_validator,
    get_data_formatter,
    SpanManager
)
from com.homedepot.magic_apron_assistant.exceptions.http import BadRequestError
from com.homedepot.magic_apron_assistant.exceptions.internal import (
    EncodingError,
    InternalStateError,
)
from com.homedepot.magic_apron_assistant.metrics.EndpointTracing import EndpointTracing
from com.homedepot.magic_apron_assistant.metrics.MetricsCollector import (
    MetricsCollector,
)
from com.homedepot.magic_apron_assistant.metrics.TraceAwareBackgroundTasks import (
    TraceAwareBackgroundTasks,
)
from com.homedepot.magic_apron_assistant.metrics.TracedDependencies import (
    SpanManager,
    TracedDataFormatter,
    TracedQuestionValidator,
    get_data_formatter,
    get_question_validator,
)

# Additional imports for missing functionalities
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.audit_utils.AuditContext import AuditContext
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestProcessingUtils import RequestProcessingUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.BigQueryUtils import BigQueryUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.BigTableUtils import BigTableUtils
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncTaskManager import AsyncTaskManager
from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantInput import MagicApronAssistantInput

logger = logging.getLogger(__name__)
retrieval_resource_router = APIRouter(prefix="/magic-apron-assistant")
metrics_collector = MetricsCollector()

# Initialize span manager
span_manager = SpanManager("maa.endpoint")


def truncate_for_logging(text: str, max_length: int = 1024) -> str:
    """Truncate text for logging with consistent length logic."""
    if len(text) <= max_length:
        return text
    return text[:max_length] + "... [truncated]"


def extract_retrieval_attributes(
    request: Request, body_data: dict, response: dict
) -> dict:
    """Extract custom attributes for retrieval endpoint tracing."""
    attributes = {}

    # Extract response-specific attributes
    if isinstance(response, dict):
        attributes["response.has_content"] = bool(response)
        if "responseSummary" in response:
            summary = response["responseSummary"].get("summaryAnswer", "")
            attributes["response.summary_length"] = len(summary)

    return attributes

@retrieval_resource_router.post("/retrieval-details")
@EndpointTracing.trace_endpoint("retrieve_details", extract_retrieval_attributes)
@limiter.limit("2/second")
async def retrieve_details(
    request: Request,
    background_tasks: TraceAwareBackgroundTasks,
    question_validator: TracedQuestionValidator = Depends(get_question_validator),
    data_formatter: TracedDataFormatter = Depends(get_data_formatter),
):
    """
    Clean endpoint implementation with tracing handled by decorators and dependencies.
    """
    start_time = time.time()
    page_type = "NA"
    device_type = "NA"
    data = None  # Initialize data to None
    validated_input_data = None  # For finally block access
    final_output = None

    try:
        # Get model name from RehubConfigOrchestrator instead of query parameter
        model_name = await RehubConfigOrchestrator.get_value_from_config_service(
            Constants.DEFAULT_MODEL_NAME
        )

        logger.info(f"Received request for /retrieval-details with model: {model_name}")

        # Model name handling (business logic only)
        RequestContext.set_model_name(model_name)
        AuditContext.set_application_endpoint("/magic-apron-assistant/retrieval-details")
        logger.info(f"Received request for /retrieval-details with model: {model_name}")

        data = await handle_request(request)

        # Validate input
        try:
            validated_input_data = MagicApronAssistantInput(**data)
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
        session_id = (
            validated_input_data.userContext.sessionId
            if validated_input_data.userContext
            else None
        )
        user_question = validated_input_data.questionContext.userQuestion or ""
        user_id = get_user_id(validated_input_data)
        AuditContext.set_device_type(device_type)
        customer_type=RequestProcessingUtils.extract_customer_type_from_header(request)
        RequestContext.set_customer_type(customer_type)
        # Metrics Context
        context_attributes = {
            "endpoint": "/retrieval-details",
            "path": request.url.path,
            "page_type": page_type,
            "device_type": device_type,
            "model": model_name,
            "environment": ConfigurationManagerUtils.environment_details or "dev",
            "project": ConfigurationManagerUtils.project_name or "hd-srch-dev",
            "region": ConfigurationManagerUtils.region or "us-central1",
            "customer_type": customer_type,
        }
        # Record context for enriching other metrics
        AsyncTaskManager.run_background(
            metrics_collector.record_request_context, context_attributes
        )

        final_output, intent = await RouterAgentService.run_router_agent(
            validated_input_data, model_name
        )

        # Check for empty response
        if not final_output:
            logger.error(
                f"Service layer returned empty output for PageType:{page_type}, DeviceType:{device_type}, UserQuestion:{validated_input_data.questionContext.userQuestion}, intent:{intent}"
            )
            raise InternalServerError(
                "Processing failed to produce a response. Error was likely swallowed by service layer."
            )

        # Schedule background tasks with trace context
        logger.info(f"Model name called {model_name}")

        # Capturing the requestContext Attributes and sending it to big query logging operations
        request_context = RequestContext.get_context()
        background_tasks.add_task(
            async_log_operations,
            validated_input_data,
            final_output,
            model_name,
            user_question,
            start_time,
            context_attributes,
            intent,
            request_context
        )

        # Clean response
        final_output = {k: v for k, v in final_output.items() if k != 'suggestedQuestionsMetadata'}
        
        AuditContext.set_response_code(200)
        return JSONResponse(content=final_output, media_type="application/json")

    except MagicApronException as e:
        e.request_data = data
        logger.error(f"MAA Exception caught in MAARetrievalResource: {type(e).__name__} - {e.message}")
        AuditContext.set_response_code(e.status_code)     
        raise
    except ValidationError as e:
        e.request_data = data
        logger.error(f"Pydantic Validation Error in MAARetrievalResource: {e.errors()}")
        AuditContext.set_response_code(422)
        # Raise as RequestValidationError to match the second file's approach
        raise RequestValidationError(errors=e.errors(), body=request) from e
    except Exception as e:
        e.request_data = data
        logger.exception("Unexpected exception in MAARetrievalResource: %s", e, exc_info=True)
        logger.exception(ExceptionHandlingUtils.format_traceback(e, "Unexpected exception in MAARetrievalResource"))
        AuditContext.set_response_code(500)  
        raise
    finally:
        latency_ms = (time.time() - start_time) * 1000
        AuditContext.update_question_metrics({"total_response_time_in_ms": latency_ms})
        background_tasks.add_task(
            async_log_audit,
            validated_input_data, final_output,AuditContext.get_context(), RequestContext.get_context()
        )
        
        try:
            logger.info(
                f"maa-request-metrics-analytics: user_question: {validated_input_data.questionContext.userQuestion}|"
                f"mcvisid: {validated_input_data.userContext.userIdentities.mcvisId}| "
                f"request_id: {RequestContext.get_request_id()}|"
                f"maa_variant_name: {RequestContext.get_maa_variant_name()}|"
                f"maa_version: {ConfigurationManagerUtils.get_version()}|"
                f"response_time: {latency_ms}ms"
            )
        except Exception:
            logger.info(
                f"Request completed for {request.url.path}. Total time: {latency_ms:.2f} ms"
            )
        # Wait for all tracers
        try:
            wait_for_all_tracers()
        except Exception as tracer_e:
            logger.error(f"Error waiting for tracers: {tracer_e}")



async def async_log_operations(validated_input_data, final_output, model_name, reformulated_question, start_time,
                               context_attributes, intent,request_context):
    """
    Background logging with automatic tracing context propagation and comprehensive error handling.
    Handles both success and error scenarios.
    """
    # Create spans normally - they'll be children of the request span
    tracer = trace.get_tracer("maa.background")

    try:
        with tracer.start_as_current_span("background.log_operations") as span:
            latency_ms = (time.time() - start_time) * 1000
            span.set_attribute("latency_ms", latency_ms)

            # ADK REFFACTOR - REMOVE ANSWER SUMMARIZATION
            # # Format and summarize (these can raise exceptions)
            # answer_formatted = await DataFormatUtils.get_formatted_output(final_output)
            # summarized_answer = (
            #     await QuestionReformulationService.summarize_single_answer(
            #         answer_formatted, model_name
            #     )
            # )
            summarized_answer = final_output.get('responseSummary', {}).get('summaryAnswer', "")

        # Run DB logging with comprehensive error handling
        log_results = await asyncio.gather(
            BigQueryUtils.log_user_conversation_details(
                validated_input_data,
                final_output,
                model_name,
                reformulated_question,
                summarized_answer,
                intent,
                request_context
            ),
            BigTableUtils.log_user_conversation_details(
                validated_input_data,
                final_output,
                model_name,
                reformulated_question,
                summarized_answer,
                request_context,

            ),
            metrics_collector.record_task_latency(latency_ms, context_attributes),
            return_exceptions=True,
        )

        # Log any errors from the logging tasks
        errors_encountered = False
        for i, result in enumerate(log_results):
            if isinstance(result, Exception):
                errors_encountered = True
                task_name = ["BigQuery Conversation", "BigTable", "Metrics"][i]
                logger.error(f"Error during async logging task '{task_name}': {type(result).__name__} - {result}")

        if not errors_encountered:
            logger.info("Async logging completed successfully in background task.")
        else:
            logger.warning("Async logging completed with errors.")

    except MagicApronException as e:
        # Log specific MAA errors from summarization/formatting before gather
        logger.exception(
            f"MAA Error during async logging/summarization setup: {type(e).__name__} - {e.message}",
            exc_info=False,
        )
    except Exception as e:
        # Log unexpected errors during setup before gather
        logger.exception(
            "Unexpected exception during async logging/summarization setup",
            e,
            exc_info=True,
        )

async def async_log_audit(validated_input_data, final_output,audit_context,request_context):
    try:
        # Run DB logging with comprehensive error handling
        log_results = await asyncio.gather( 
            BigQueryUtils.log_audit_metrics(validated_input_data, final_output,audit_context,request_context),
            return_exceptions=True)

        # Log any errors from the logging tasks
        errors_encountered = False
        for i, result in enumerate(log_results):
            if isinstance(result, Exception):
                errors_encountered = True
                task_name = ["BigQuery Audit"][i]
                logger.error(f"Error during async logging task '{task_name}': {type(result).__name__} - {result}")

        if not errors_encountered:
            logger.info("Async logging completed successfully in background task.")
        else:
            logger.warning("Async logging completed with errors.")

    except MagicApronException as e:
        # Log specific MAA errors from summarization/formatting before gather
        logger.exception(f"MAA Error during async audit logging step: {type(e).__name__} - {e.message}", exc_info=False)
    except Exception as e:
        # Log unexpected errors during setup before gather
        logger.exception("Unexpected exception during async audit logging step", e, exc_info=True)

# Helper functions
def get_user_id(validated_input_data: MagicApronAssistantInput) -> str:
    """Extract user ID from validated input."""
    if (
        validated_input_data.userContext
        and validated_input_data.userContext.userIdentities
    ):
        return (
            validated_input_data.userContext.userIdentities.svocId
            or validated_input_data.userContext.userIdentities.mcvisId
        )
    return None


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
            # Normalize paint image to GCS before validation/router so state only sees gs://
            session_id_raw = (
                data.get("userContext", {}).get("sessionId")
                if isinstance(data, dict) else None
            ) or "session"
            user_id_raw = (
                data.get("userContext", {}).get("userIdentities", {}).get("mcvisId")
                if isinstance(data, dict) else None
            ) or "unknown"
            paint_ctx = data.get("paintContext") if isinstance(data, dict) else None
            paint_img = paint_ctx.get("image") if isinstance(paint_ctx, dict) else None
            if paint_img:
                normalized = CloudStorageUtils.normalize_and_upload_paint_image(paint_img, user_id_raw, session_id_raw, is_inpainted=False)
                if normalized != paint_img:
                    paint_ctx["image"] = normalized
                    data["paintContext"] = paint_ctx
                    logger.info("Normalized paintContext.image to GCS URI before routing: %s", normalized)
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




