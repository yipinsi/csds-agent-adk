import contextvars
from datetime import datetime, timezone
from typing import Optional, Dict, Any
from com.homedepot.magic_apron_assistant.constants import Constants

class RequestContext:
    """
    Utility class to store request-scoped context variables.
    Maintains model name information throughout a request lifecycle.
    Set early in the request processing and cleared after response is sent.
    """

    # Context variable to store request data
    _request_context = contextvars.ContextVar("request_context", default=None)

    @classmethod
    def _get_context(cls) -> Dict[str, Any]:
        """Helper method to get or initialize the context dict."""
        context = cls._request_context.get()
        if context is None:
            context = {}
            cls._request_context.set(context)
        return context

    @classmethod
    def get_context(cls) -> Optional[Dict[str, Any]]:
        """Helper method to get context."""
        return cls._request_context.get()

    @classmethod
    def set_request_id(cls, request_id: str) -> None:
        context = cls._get_context()
        context["request_id"] = request_id

    @classmethod
    def get_request_id(cls) -> Optional[str]:
        context = cls._get_context()
        return context.get("request_id")

    @classmethod
    def set_model_name(cls, model_name: str) -> None:
        context = cls._get_context()
        context["model_name"] = model_name

    @classmethod
    def get_model_name(cls) -> Optional[str]:
        context = cls._get_context()
        return context.get("model_name")

    @classmethod
    def set_model_override_name(cls, model_override_name: str) -> None:
        context = cls._get_context()
        context["model_override_name"] = model_override_name

    @classmethod
    def get_model_override_name(cls) -> Optional[str]:
        context = cls._get_context()
        return context.get("model_override_name")

    @classmethod
    def get_effective_model_name(cls) -> Optional[str]:
        context = cls._get_context()
        return context.get("model_override_name") or context.get("model_name")

    @classmethod
    def get_intent_classifier_headers(cls) -> Dict[str, str]:
        # When thinking setting is enabled by default,
        # QIC sets the thinking setting to 0. i.e., no-thinking! I know very confusing
        return {"x-thinking-setting": Constants.QIC_THINKING_BUDGET_KEY}

    @classmethod
    def set_forced_trace(cls, forced_trace: bool) -> None:
        context = cls._get_context()
        context["forced_trace"] = forced_trace

    @classmethod
    def get_forced_trace(cls) -> Optional[bool]:
        context = cls._get_context()
        return context.get("forced_trace", False)

    @classmethod
    def set_maa_variant_name(cls, variant_name: str) -> None:
        context = cls._get_context()
        context["maa_variant_name"] = variant_name

    @classmethod
    def get_maa_variant_name(cls) -> Optional[str]:
        context = cls._get_context()
        return context.get("maa_variant_name")
    
    """traffic type to differentiate between internal and external traffic """

    @classmethod
    def set_traffic_type(cls, traffic_type: str) -> None:
        context = cls._get_context()
        context["maa_traffic_type"] = traffic_type

    @classmethod
    def get_traffic_type(cls) -> Optional[str]:
        context = cls._get_context()
        return context.get("maa_traffic_type")

    @classmethod
    def set_received_timestamp(cls) -> None:
        context = cls._get_context()
        context["received_timestamp"] = datetime.now(timezone.utc).isoformat()

    @classmethod
    def get_received_timestamp(cls) -> Optional[str]:
        context = cls._get_context()
        return context.get("received_timestamp")

    @classmethod
    def set_customer_type(cls, customer_type: str) -> None:
        context = cls._get_context()
        context["customer_type"] = customer_type

    @classmethod
    def get_customer_type(cls) -> Optional[str]:
        context = cls._get_context()
        return context.get("customer_type") or ""

    @classmethod
    def clear(cls) -> None:
        """Clear request context after response is sent."""
        cls._request_context.set(None)