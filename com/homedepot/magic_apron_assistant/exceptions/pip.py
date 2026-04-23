from .base import MagicApronException


class PIPProcessingError(MagicApronException):
    """General error during PIP details processing."""
    def __init__(self, message: str = "Error processing PIP details."):
        super().__init__(message, error_code="MAA-1601", status_code=531)

