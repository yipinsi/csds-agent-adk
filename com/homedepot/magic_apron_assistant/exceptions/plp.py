from .base import MagicApronException


class PLPProcessingError(MagicApronException):
    """General error during PLP details processing."""
    def __init__(self, message: str = "Error processing PLP details."):
        super().__init__(message, error_code="MAA-1601", status_code=531)

