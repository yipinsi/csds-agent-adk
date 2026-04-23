from .base import MagicApronException


class PromptParsingError(MagicApronException):
    """Raised when parsing LLM responses (JSON, literal_eval) fails."""
    def __init__(self, message: str = "Error parsing response format.", raw_response: str = None):
        full_message = f"{message} | Raw Response: '{raw_response}'" if raw_response else message
        super().__init__(full_message, error_code="MAA-1802") # Status 580 is default
        self.raw_response = raw_response

class LLMResponseParsingError(MagicApronException):
    """Raised specifically for LLM string parsing failures (literal_eval)."""
    def __init__(self, message: str = "Error parsing LLM response string.", raw_response: str = None):
        full_message = f"{message} | Raw Response: '{raw_response}'" if raw_response else message
        super().__init__(full_message, error_code="MAA-1503", status_code=540)

class SearchExecutionError(MagicApronException):
    """Raised when the search execution itself fails."""
    def __init__(self, message: str = "Error executing search."):
        super().__init__(message, error_code="MAA-1703", status_code=541)

class SearchDetailsFormattingError(MagicApronException):
    """Raised during formatting of search results (e.g., NoneType iteration)."""
    def __init__(self, message: str = "Error formatting search details."):
        super().__init__(message, error_code="MAA-1704", status_code=542)

class IntentDetectionError(MagicApronException):
    """Raised when intent detection fails within the search process."""
    def __init__(self, message: str = "Error detecting intent."):
        super().__init__(message, error_code="MAA-1801", status_code=543)

class ProductDataFormattingError(MagicApronException):
    """Raised during formatting of product data within search."""
    def __init__(self, message: str = "Error formatting product data."):
        super().__init__(message, error_code="MAA-1804", status_code=544)