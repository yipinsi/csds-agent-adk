import json
import traceback
from collections import OrderedDict
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from slowapi.errors import RateLimitExceeded

from com.homedepot.magic_apron_assistant.exceptions.http import BadRequestError
# Assuming DataFormatUtils is imported correctly in this file
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils

# Assuming MagicApronException is imported correctly
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException, InternalServerError

# Assuming logger is configured in this file or imported
import logging
logger = logging.getLogger(__name__)


class ExceptionHandlingUtils:
    @staticmethod
    def generate_error_response(data, exception=None):
        """
        Generates a consistent error response format.

        Args:
            data (dict): The original request body data.
            exception (Exception, optional): The exception object. Can be a standard Exception,
                                             a MagicApronException, RequestValidationError,
                                             HTTPException, RateLimitExceeded, or a wrapper
                                             with a to_dict method.
                                             Defaults to None.

        Returns:
            OrderedDict: The formatted error response dictionary.
        """
        try:
            if not data:
                prev_exception_msg = str(exception) if exception else "No nested exception provided"
                raise BadRequestError(f"Request data is empty or invalid while generating error response. {prev_exception_msg}")
            # Extract userContext, pageContext, questionContext from the original request data
            user_context_data = data.get("userContext", {})
            user_identities = user_context_data.get("userIdentities", {})

            user_context = {
                "userIdentities": {
                    "mcvisId": user_identities.get("mcvisId"),
                    "svocId": user_identities.get("svocId"),
                },
                "sessionId": user_context_data.get("sessionId"),
                "storeId": user_context_data.get("storeId"),
                "zipCode": user_context_data.get("zipCode"),
                "deviceType": user_context_data.get("deviceType"),
                "language": user_context_data.get("language"),
            }

            page_context_data = data.get("pageContext", {})
            page_context = {
                "pageType": page_context_data.get("pageType"),
                "referrerPage": page_context_data.get("referrerPage"),
                "timestamp": page_context_data.get("timestamp"),
            }

            question_context_data = data.get("questionContext", {})
            user_question = question_context_data.get("userQuestion")

            # Initialize default response components (empty for error)
            response_summary = {"userQuestion": user_question, "summaryAnswer": ""}
            related_content = {"relatedSearchResults": [], "recommendations": {}}

            # --- Construct exceptionDetails ---
            exception_details = {}

            # *** ADD/MODIFY THESE BLOCKS TO HANDLE SPECIFIC FRAMEWORK EXCEPTIONS DIRECTLY ***

            if isinstance(exception, RequestValidationError):
                # Handle Pydantic RequestValidationError
                logger.error(f"Formatting RequestValidationError: {exception.errors()}", exc_info=False)
                exception_details = {
                    'error_code': '422',
                    'message': 'Request validation failed',
                    'type': 'validation',
                    'exception_name': type(exception).__name__,
                    'detail': DataFormatUtils.sanitize_exception_detail(exception.errors()),
                }
            elif isinstance(exception, HTTPException):
                 # Handle FastAPI HTTPException
                 logger.warning(f"Formatting HTTPException: Status={exception.status_code}, Detail='{exception.detail}'", exc_info=False)
                 exception_details = {
                     'error_code': str(exception.status_code), # Use status code as error code
                     'message': exception.detail, # Use detail as the message
                     'type': 'http',
                     'exception_name': type(exception).__name__,
                     'detail': getattr(exception, 'detail', str(exception)), # Include detail again or fallback
                 }
            elif isinstance(exception, RateLimitExceeded):
                 # Handle SlowAPI RateLimitExceeded
                 logger.warning(f"Formatting RateLimitExceeded: Detail='{exception.detail}'", exc_info=False)
                 exception_details = {
                     'error_code': '429', # Standard code for rate limit
                     'message': 'Rate limit exceeded. Please try again later.', # Standard message
                     'type': 'rate_limit',
                     'exception_name': type(exception).__name__,
                     'detail': getattr(exception, 'detail', str(exception)), # Include detail or fallback
                 }
            # *** KEEP YOUR EXISTING LOGIC BELOW THIS BLOCK FOR CUSTOM EXCEPTIONS OR FALLBACK ***
            elif exception and hasattr(exception, 'to_dict') and callable(getattr(exception, 'to_dict')):
                # Handle custom exceptions/wrappers with a to_dict method (like MagicApronException)
                try:
                    exception_details = exception.to_dict()
                    # Ensure basic fields are present if to_dict is minimal
                    exception_details.setdefault("type", type(exception).__name__)
                    exception_details.setdefault("message", str(exception)) # Fallback message
                    exception_details.setdefault("details", getattr(exception, "args", None)) # Fallback details
                except Exception as to_dict_err:
                    # Handle errors within the to_dict method itself
                    logger.error(f"Error calling to_dict on exception {type(exception).__name__}: {to_dict_err}", exc_info=True)
                    exception_details = {
                        "type": type(exception).__name__,
                        "message": f"Error formatting exception details: {to_dict_err}",
                        "original_message": str(exception),
                        "details": getattr(exception, "args", None),
                    }
            elif exception:
                # Handle standard Python exceptions without to_dict (generic fallback)
                exception_details = {
                    "type": type(exception).__name__,
                    "message": str(exception),
                    "details": getattr(exception, "args", None),
                    # Optionally add a simplified stack trace for unexpected errors here
                    # "stack_trace": traceback.format_exc().splitlines() # Be cautious with full stack traces in responses
                }
            else:
                 # Case where no exception object was passed
                 exception_details = {"message": "No specific exception details available."}


            # Construct the final output JSON using OrderedDict for consistent key order
            final_output = OrderedDict({
                "userContext": user_context,
                "pageContext": page_context,
                "responseSummary": response_summary,
                "relatedContent": related_content,
                "suggestedQuestions": [],
                "followUpQuestions": [],
                "additionalDetails": {
                    "inquiryDetails": {
                        "description": "We are not able to process your request at this time. Please try again later. If the problem persists, please contact us.",
                        "referenceUrl": "https://www.homedepot.com/c/customer-service",
                        "telephoneNumber": "1-800-430-3376"
                    }
                },
                "exceptionDetails": exception_details # Use the dictionary constructed above
            })

            return final_output

        except Exception as e:
            # This catches errors *within* the generate_error_response function itself
            logger.exception(f"Critical error during error response generation. | {ExceptionHandlingUtils.format_traceback(e)}")

            # Return a minimal, safe error response if generation fails
            exception_details_fallback = {
                "type": type(e).__name__,
                "message": "Failed to generate detailed error response.",
                "details": str(e),
            }

            error_response_fallback = OrderedDict({
                 "userContext": {
                    "userIdentities": {"mcvisId": "", "svocId": ""},
                    "sessionId": "",
                    "storeId": "",
                    "zipCode": "",
                    "deviceType": "",
                    "language": "",
                },
                "pageContext": {
                    "pageType": "",
                    "referrerPage": "",
                    "timestamp": "",
                },
                "responseSummary": {"summaryAnswer": ""},
                "relatedContent": {"relatedSearchResults": [], "recommendations": {}},
                "suggestedQuestions": [],
                "followUpQuestions": [],
                "additionalDetails": {
                    "inquiryDetails": {
                        "description": "An unexpected error occurred and we could not generate a proper error response.",
                        "referenceUrl": "https://www.homedepot.com/c/customer-service",
                        "telephoneNumber": "1-800-430-3376"
                    }
                },
                "exceptionDetails": exception_details_fallback
            })

            return error_response_fallback

    @staticmethod
    def format_traceback(exception, msg=""):
        tb = traceback.format_exc()
        tb_single_line = tb.replace('\n', ' | ')
        error_str = f"Exception: {exception} | {msg}| Traceback: {tb_single_line}"
        return error_str