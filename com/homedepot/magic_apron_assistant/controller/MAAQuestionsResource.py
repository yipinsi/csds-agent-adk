import json
import logging
import time
from fastapi import APIRouter, Query, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from langchain_core.tracers.langchain import wait_for_all_tracers
from pydantic import ValidationError
from com.homedepot.magic_apron_assistant.utils.common_utils.RateLimiter import limiter
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException, InternalServerError
from com.homedepot.magic_apron_assistant.exceptions.http import BadRequestError
from com.homedepot.magic_apron_assistant.exceptions.internal import EncodingError, SuggestedQuestionsGenerationError
from com.homedepot.magic_apron_assistant.services.QuestionGenerationDetailsService import QuestionGenerationDetailsService
from com.homedepot.magic_apron_assistant.metrics.MetricsCollector import MetricsCollector
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantQuestionGenerator import MagicApronAssistantQuestions
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestProcessingUtils import RequestProcessingUtils
# Define FastAPI Router
generate_questions_resource_router = APIRouter(prefix="/magic-apron-assistant")

logger = logging.getLogger(__name__)
metrics_collector = MetricsCollector()

@generate_questions_resource_router.post("/generate-questions")
@limiter.limit("10/second")
async def generate_questions(
    request: Request,
):
    data = {}
    start_time = time.time()

    try:
        model_name = await RehubConfigOrchestrator.get_value_from_config_service(Constants.DEFAULT_MODEL_NAME)
        customer_type = RequestProcessingUtils.extract_customer_type_from_header(request)
        RequestContext.set_customer_type(customer_type)
        RequestContext.set_model_name(model_name)
        logger.info(f"Model Name received: {model_name}")



        data = await handle_request(request)



        try:
            # Validate input data using Pydantic
            validated_input_data = MagicApronAssistantQuestions(**data)
        except ValidationError as e:
            logger.error(f"Input validation failed: {e.errors()}")
            # Attach request data to the exception for the global handler
            e.request_data = data
            # Let the global RequestValidationError handler manage this
            raise e # Re-raise the validation error

        page_type = validated_input_data.pageContext.pageType if validated_input_data.pageContext.pageType.strip() else "NA"
        device_type = validated_input_data.userContext.deviceType if validated_input_data.userContext.deviceType.strip() else "NA"
        final_output:dict = await QuestionGenerationDetailsService.process_question_generation_request(
            model_name, validated_input_data
        )

        # Calculate latency
        latency_ms = (time.time() - start_time) * 1000

        if not final_output:
            raise SuggestedQuestionsGenerationError(f"Suggested questions returned empty for request: {data}")

        logger.info(f"Generate questions PageType:{page_type} | DeviceType:{device_type} | Total response time: {latency_ms:.2f} ms")

        final_output = {k: v for k, v in final_output.items() if k != 'suggestedQuestionsMetadata'}

        return JSONResponse(content=final_output, media_type="application/json")

    except ValidationError as e:
        e.request_data = data
        logger.error(f"Pydantic Validation Error in MAAQuestionResource: {e.errors()}")
        # Raise as standard HTTPException for now, will be caught by validation handler
        raise RequestValidationError(errors=e.errors(), body=request) from e

    except MagicApronException as e:
        # Attach request data for logging/response generation
        e.request_data = data
        logger.error(f"MAA Exception caught in MAAQuestionResource: {type(e).__name__} - {e.message}")
        # Re-raise for global handler
        raise


    except Exception as e:
        # Attach request data for the global handler
        e.request_data = data
        logger.exception(f"Unexpected exception in MAAQuestionResource: %s", e, exc_info=True)
        logger.exception(ExceptionHandlingUtils.format_traceback(e, "Unexpected exception in MAAQuestionResource"))
        # Raise the original exception, letting the generic handler wrap it
        raise e

    finally:
        try:
            wait_for_all_tracers()
        except Exception as tracer_e:
            logger.error(f"Error waiting for tracers: {tracer_e}")


async def handle_request(request: Request) -> dict:
    """Parse request body with error handling and UTF-8 validation."""
    try:
        valid_utf8 = False
        # Get the raw body bytes
        body_bytes = await request.body()

        # Try strict decoding first
        try:
            body_text = body_bytes.decode('utf-8')
            valid_utf8 = True
        except UnicodeDecodeError:
            # If that fails, decode with replacement
            body_text = body_bytes.decode('utf-8', errors='replace')
            valid_utf8 = False

        # Log if replacements were made
        if not valid_utf8:
            # Count how many replacement characters were inserted
            replacement_count = body_text.count('�')
            # Log the count / payload for basic metric and debugging
            logger.error(
                f"request body invalid utf-8 invalid chars replaced count: {replacement_count} | raw_invalid_request_body: {truncate_for_logging(body_text)}")

        # Parse JSON
        try:
            data = json.loads(body_text)
            return data
        except json.JSONDecodeError as e:
            # Log the payload for debugging purposes
            logger.error(f"Invalid JSON payload: {e} | (possibly truncated): {truncate_for_logging(body_text)}")
            raise BadRequestError(f"Invalid JSON format in request body: {e}") from e

    except Exception as e:
        logger.error(f"Unexpected error processing request: | {ExceptionHandlingUtils.format_traceback(e)}")
        raise InternalServerError("Server error processing request") from e


def truncate_for_logging(text: str, max_length: int = 1024) -> str:
    """Truncate text for logging with consistent length logic."""
    if len(text) <= max_length:
        return text
    return text[:max_length] + "... [truncated]"