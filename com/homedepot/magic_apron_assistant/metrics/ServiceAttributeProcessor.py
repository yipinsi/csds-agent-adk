import os
import logging
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace import TracerProvider, SpanProcessor

# Your existing configuration imports
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)


class ServiceAttributeProcessor(SpanProcessor):
    """Adds service attributes to all spans automatically."""

    def __init__(self, service_name=None, environment=None):
        """
        Initialize with service name and environment.

        Args:
            service_name: Service name to add to spans
            environment: Environment name to add to spans
        """
        self.service_name = service_name
        self.environment = environment

        # If not provided, try to get from ConfigurationManagerUtils
        if not self.service_name:
            if os.getenv("ENV") == "LOCAL":
                env = os.getenv("ENV")
            else:
                env = ConfigurationManagerUtils.environment_details
            self.service_name = f"magic-apron-assistant-{env}"

        if not self.environment:
            if os.getenv("ENV").lower() == "LOCAL".lower():
                env = os.getenv("ENV").lower()
            else:
                env = ConfigurationManagerUtils.environment_details
            self.environment = env

        logger.info(f"ServiceAttributeProcessor initialized with service={self.service_name}, env={self.environment}")

    def on_start(self, span, parent_context=None):
        """Add service attributes when the span starts."""
        if span and hasattr(span, "set_attribute"):
            span.set_attribute("service.name", self.service_name)
            span.set_attribute("service.environment", self.environment)

    def on_end(self, span):
        """Do nothing on span end."""
        pass

    def shutdown(self):
        """Do nothing on shutdown."""
        pass

    def force_flush(self, timeout_millis=30000):
        """Do nothing on force flush."""
        pass


# Update in setup_tracing function to add this processor
def add_service_attribute_processor(tracer_provider):
    """Add the service attribute processor to a tracer provider."""
    if os.getenv("ENV") == "LOCAL":
        env = os.getenv("ENV")
    else:
        env = ConfigurationManagerUtils.environment_details
    service_name = f"magic-apron-assistant-{env}"

    # Add processor that will automatically add service attributes to all spans
    service_processor = ServiceAttributeProcessor(service_name=service_name, environment=env)
    tracer_provider.add_span_processor(service_processor)
    logger.info(f"Added ServiceAttributeProcessor for service={service_name}")

    return tracer_provider