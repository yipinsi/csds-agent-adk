from .base import MagicApronException

# Using MAA codes but marking as non-custom to return standard HTTP status codes
class BadRequestError(MagicApronException):
    """Represents a 400 Bad Request error."""
    def __init__(self, message: str = "Bad Request."):
        super().__init__(message, error_code="400", status_code=400, is_custom_error=False)

class UnauthorizedError(MagicApronException):
    """Represents a 401 Unauthorized error."""
    def __init__(self, message: str = "Unauthorized."):
        super().__init__(message, error_code="401", status_code=401, is_custom_error=False)

class ForbiddenError(MagicApronException):
    """Represents a 403 Forbidden error."""
    def __init__(self, message: str = "Forbidden."):
        super().__init__(message, error_code="403", status_code=403, is_custom_error=False)

class NotFoundError(MagicApronException):
    """Represents a 404 Not Found error."""
    def __init__(self, message: str = "Resource Not Found."):
        super().__init__(message, error_code="404", status_code=404, is_custom_error=False)

class RateLimitExceededError(MagicApronException):
    """Represents a 429 Too Many Requests error."""
    def __init__(self, message: str = "Rate limit exceeded."):
        super().__init__(message, error_code="429", status_code=429, is_custom_error=False)

# --- 5xx Errors (Wrapped for consistency, still standard HTTP) ---
class StandardInternalServerError(MagicApronException):
    """Represents a standard 500 Internal Server Error."""
    def __init__(self, message: str = "Internal Server Error."):
        super().__init__(message, error_code="500", status_code=500, is_custom_error=False)

class BadGatewayError(MagicApronException):
    """Represents a 502 Bad Gateway error."""
    def __init__(self, message: str = "Bad Gateway."):
        super().__init__(message, error_code="502", status_code=502, is_custom_error=False)

class ServiceUnavailableError(MagicApronException):
    """Represents a 503 Service Unavailable error."""
    def __init__(self, message: str = "Service Unavailable."):
        super().__init__(message, error_code="503", status_code=503, is_custom_error=False)

class GatewayTimeoutError(MagicApronException):
    """Represents a 504 Gateway Timeout error."""
    def __init__(self, message: str = "Gateway Timeout."):
        super().__init__(message, error_code="504", status_code=504, is_custom_error=False)