import logging
import traceback

logger = logging.getLogger(__name__)


class MagicApronException(Exception):
    """Base exception class for all Magic Apron Assistant specific errors."""

    def __init__(self, message: str, error_code: str = "MAA-1999", status_code: int = 580,
                 is_custom_error: bool = True):
        """
        Initializes the MagicApronException.

        Args:
            message (str): The human-readable error message.
            error_code (str): The MAA-specific error code (e.g., "MAA-1101") or standard HTTP code ("400", "500").
            status_code (int): The HTTP status code to return. Defaults to 580 for custom MAA errors.
            is_custom_error (bool): Flag indicating if this is a custom MAA error (uses 580) or should use standard HTTP codes.
        """
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code if is_custom_error else int(
            error_code)  # Use error_code as status for non-custom
        self.is_custom_error = is_custom_error

        # Capture the stack trace when the exception is created
        self.stack_trace = self._get_formatted_stack_trace()
        self.exception_name = self.__class__.__name__

        logger.error(
            f"MagicApronException Raised: Code={self.error_code}, Status={self.status_code}, Message='{self.message}'",
            exc_info=False)  # Log without full stack trace by default

    def _get_formatted_stack_trace(self):
        """Get a formatted version of the current stack trace."""
        stack = traceback.extract_stack()[:-1]  # Remove the current frame

        # Format stack trace entries into a list of strings
        formatted_trace = []
        for frame in stack:
            file_name = frame.filename
            line_number = frame.lineno
            function_name = frame.name
            formatted_trace.append(f"{file_name}:{line_number} in {function_name}")

        # Return the 3 most recent frames for readability (adjust as needed)
        # Exclude the exception creation frames
        return formatted_trace[-5:-1] if len(formatted_trace) > 5 else formatted_trace

    def to_dict(self) -> dict:
        """Converts the exception details to a dictionary suitable for JSON response."""
        return {
            "error_code": self.error_code,
            "message": self.message,
            "type": "custom" if self.is_custom_error else "http",
            "exception_name": self.exception_name,
            "stack_trace": self.stack_trace
        }

# Fallback for truly unexpected internal errors
class InternalServerError(MagicApronException):
    """Represents an unexpected internal server error (MAA-1999)."""
    def __init__(self, message: str = "An unexpected internal server error occurred.", original_exception: Exception = None):
        detailed_message = f"{message}: {str(original_exception)}" if original_exception else message
        super().__init__(
            message=detailed_message,
            error_code="MAA-1999",
            status_code=580, # Always 580 for MAA-1999
            is_custom_error=True
        )
        if original_exception:
             # Log the original exception with stack trace for debugging
            logger.exception(f"Original exception leading to MAA-1999: {original_exception}", exc_info=True)