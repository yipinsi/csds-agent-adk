from .base import MagicApronException

class DependencyException(MagicApronException):
    """Base class for errors related to external dependencies."""
    def __init__(self, message: str, error_code: str = "MAA-1000", status_code: int = 580):
        super().__init__(message, error_code, status_code, is_custom_error=True)

class FailedDependencyError(DependencyException):
    """Raised when a downstream service fails or times out (Maps to 424)."""
    def __init__(self, service_name: str, reason: str = "Failed or timed out"):
        message = f"Dependency failed: Service '{service_name}' {reason}."
        # Use 424 status code as requested in the wiki for these types of errors
        super().__init__(message, error_code="MAA-1002", status_code=424)
        # Override is_custom_error to False so it returns 424 instead of 580
        self.is_custom_error = False

class LLMConnectionError(DependencyException):
    """Raised for issues connecting to the LLM."""
    def __init__(self, message: str = "Error connecting to the Language Model."):
        super().__init__(message, error_code="MAA-1504", status_code=520)

class VectorDBConnectionError(DependencyException):
    """Raised for issues connecting to the Vector Database."""
    def __init__(self, message: str = "Error connecting to the Vector Database."):
        super().__init__(message, error_code="MAA-1902", status_code=521) # Assigning a generic internal code for now

class GraphQLRequestError(DependencyException):
    """Raised for errors during GraphQL requests (e.g., product info)."""
    def __init__(self, message: str = "Error executing GraphQL request."):
        super().__init__(message, error_code="MAA-1101", status_code=522)

class RecommendationAPIError(DependencyException):
    """Raised for errors calling recommendation APIs."""
    def __init__(self, message: str = "Error fetching recommendations."):
        super().__init__(message, error_code="MAA-1102", status_code=550)

class TaxonomyFetchError(DependencyException):
    """Raised when fetching product taxonomy fails."""
    def __init__(self, message: str = "Failed to fetch product taxonomy."):
        super().__init__(message, error_code="MAA-1201", status_code=523)

class MetadataFetchError(DependencyException):
    """Raised when fetching metadata fails."""
    def __init__(self, message: str = "Failed to fetch metadata."):
        super().__init__(message, error_code="MAA-1401", status_code=524)

class FulfillmentDetailsFetchError(DependencyException):
    """Raised when fetching fulfillment details fails."""
    def __init__(self, message: str = "Failed to fetch fulfillment details."):
        super().__init__(message, error_code="MAA-1505", status_code=525)

class QuestionAnswerFetchError(DependencyException):
    """Raised when fetching Q&A data fails."""
    def __init__(self, message: str = "Failed to fetch Q&A data."):
        super().__init__(message, error_code="MAA-1507", status_code=526)

class IntentClassificationFailure(DependencyException):
    """Raised specifically when the intent classification service fails."""
    def __init__(self, message: str = "Failed to fetch intent classification."):
        super().__init__(message, error_code="MAA-1202", status_code=527)

class IntentClassificationBadRequest(DependencyException):
    """Raised specifically when the intent classification service fails."""
    def __init__(self, message: str = "Failed to fetch intent classification."):
        super().__init__(message, error_code="MAA-1202", status_code=528)

class IntentClassificationTimeOut(DependencyException):
    """Raised specifically when the intent classification service fails."""
    def __init__(self, message: str = "Failed to fetch intent classification."):
        super().__init__(message, error_code="MAA-1202", status_code=529)