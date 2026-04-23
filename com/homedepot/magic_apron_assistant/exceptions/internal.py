from .base import MagicApronException

class InternalStateError(MagicApronException):
    """Raised for unexpected internal states like None values or missing keys."""
    def __init__(self, message: str = "Unexpected internal state encountered."):
        super().__init__(message, error_code="MAA-1901", status_code=551)

class EncodingError(MagicApronException):
    """Raised for encoding/decoding issues (e.g., UTF-8 problems)."""
    def __init__(self, message: str = "Character encoding or decoding error."):
        # Although an internal error, could be triggered by bad client data (400)
        # or internal processing (5xx). Using MAA code + 580 for now.
        super().__init__(message, error_code="MAA-1903", status_code=552)


class PromptExecutionError(MagicApronException):
    """Raised for errors during prompt execution, like token limits."""

    def __init__(self, message: str = "Error executing prompt."):
        super().__init__(message, error_code="MAA-1205", status_code=553)


class FinalAnswerGenerationError(MagicApronException):
    """Raised when generating the final answer in PIP/PLP fails."""

    def __init__(self, message: str = "Error generating final answer."):
        super().__init__(message, error_code="MAA-1207", status_code=530)


class SuggestedQuestionsGenerationError(MagicApronException):
    """Error during suggested questions generation for PIP/PLP."""

    def __init__(self, message: str = "Error generating suggested questions."):
        super().__init__(message, error_code="MAA-1602", status_code=532)


class FinalResponseFormattingError(MagicApronException):
    """Error formatting the final response in PIP/PLP service."""

    def __init__(self, message: str = "Error formatting final response."):
        super().__init__(message, error_code="MAA-1604", status_code=533)
# New internal code