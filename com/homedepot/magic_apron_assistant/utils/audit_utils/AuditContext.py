import contextvars
from typing import Dict, Any, List, Optional

class AuditContext:
    """
    Utility class to store audit-specific context variables for BigQuery logging.
    Maintains audit metrics throughout a request lifecycle and persists beyond
    RequestContext.clear() to support asynchronous audit logging.
    
    This context is NOT cleared by RequestContextMiddleware, ensuring metrics
    are available for async BigQuery logging tasks.
    """

    # Context variable to store audit data
    _audit_context = contextvars.ContextVar("audit_context", default=None)

    @classmethod
    def _get_context(cls) -> Dict[str, Any]:
        """Helper method to get or initialize the audit context dict."""
        context = cls._audit_context.get()
        if context is None:
            context = {}
            cls._audit_context.set(context)
        return context

    @classmethod
    def get_context(cls) -> Optional[Dict[str, Any]]:
        """Get the full audit context."""
        return cls._audit_context.get()

    # Question-level metrics
    @classmethod
    def set_question_metrics(cls, metrics: Dict[str, Any]) -> None:
        """Set question-level metrics (total latency, response code, etc.)"""
        context = cls._get_context()
        context["question_metrics"] = metrics

    @classmethod
    def get_question_metrics(cls) -> Dict[str, Any]:
        """Get question-level metrics."""
        context = cls._get_context()
        return context.get("question_metrics", {})

    @classmethod
    def update_question_metrics(cls, updates: Dict[str, Any]) -> None:
        """Update question metrics with new values."""
        context = cls._get_context()
        existing = context.get("question_metrics", {})
        existing.update(updates)
        context["question_metrics"] = existing

    # Module-level metrics (for individual LLM calls)
    @classmethod
    def add_module_metric(cls, metric: Dict[str, Any]) -> None:
        """Append a module metric to the list for this request."""
        context = cls._get_context()
        if "module_metrics" not in context or not isinstance(context.get("module_metrics"), list):
            context["module_metrics"] = []
        context["module_metrics"].append(metric)

    @classmethod
    def get_module_metrics(cls) -> List[Dict[str, Any]]:
        """Return all module metrics recorded for this request."""
        context = cls._get_context()
        metrics = context.get("module_metrics")
        return metrics if isinstance(metrics, list) else []

    @classmethod
    def add_http_call_metric(cls, http_call_data: Dict[str, Any]) -> None:
        """Record an external HTTP call made during this request."""
        context = cls._get_context()
        if "http_call_metrics" not in context or not isinstance(context.get("http_call_metrics"), list):
            context["http_call_metrics"] = []
        context["http_call_metrics"].append(http_call_data)

    @classmethod
    def get_http_call_metrics(cls) -> List[Dict[str, Any]]:
        """Return all HTTP call metrics for this request."""
        context = cls._get_context()
        metrics = context.get("http_call_metrics")
        return metrics if isinstance(metrics, list) else []

    # Response code tracking
    @classmethod
    def set_response_code(cls, response_code: int) -> None:
        """Set the HTTP response code for this request."""
        context = cls._get_context()
        context["response_code"] = response_code

    @classmethod
    def get_response_code(cls) -> str:
        """Get the response code for this request, defaulting to 200 for successful requests."""
        context = cls._get_context()
        return str(context.get("response_code", 200))
    
    @classmethod
    def set_application_endpoint(cls, endpoint: str) -> None:
        """Set the application endpoint for this request."""
        context = cls._get_context()
        context["application_endpoint"] = endpoint
    
    @classmethod
    def set_device_type(cls, device_type: str) -> None:
        """Set the device type for this request."""
        context = cls._get_context()
        context["device_type"] = device_type

    @classmethod
    def clear(cls) -> None:
        """
        Clear the audit context. Should be called at the end of async logging tasks,
        NOT in the main request middleware.
        """
        cls._audit_context.set(None)

