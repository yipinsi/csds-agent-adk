import logging
import os
import uuid
import psutil
from typing import Dict, Optional, Any
from opentelemetry import metrics
from opentelemetry.metrics import Observation
from pybreaker import CircuitBreaker

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.metrics.SetupOpenTelemetry import get_meter

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Create circuit breaker for metrics operations
metrics_circuit = CircuitBreaker(
    fail_max=5,
    reset_timeout=60,
    exclude=[ValueError, TypeError]
)


class MetricsCollector:
    """Optimized collector for application metrics with attribute support."""

    metrics_measurement_map = None
    opentelemetry_meter = None
    UUID = None
    _initialized = False
    _instance = None

    # Dictionary to track request contexts by path
    _request_contexts = {}

    def __new__(cls, *args, **kwargs):
        """Singleton pattern to ensure only one MetricsCollector exists."""
        if cls._instance is None:
            cls._instance = super(MetricsCollector, cls).__new__(cls)
        return cls._instance

    def __init__(self, service_name="magic-apron-assistant"):
        """Initialize MetricsCollector if not already initialized."""
        if MetricsCollector._initialized:
            return

        MetricsCollector.metrics_measurement_map = {}
        MetricsCollector.UUID = uuid.uuid4().hex
        MetricsCollector.service_name = service_name
        MetricsCollector._request_contexts = {}

        try:
            # Get the meter and initialize our metrics
            MetricsCollector.set_gcp_metric_meter_provider()
            MetricsCollector.initialize_metric_meters()

            # Set initial values for all metrics to ensure they have valid values
            MetricsCollector.set_initial_metric_values()

            MetricsCollector._initialized = True
            logger.info("MetricsCollector initialized successfully")
        except Exception as e:
            logger.exception("Failed to initialize MetricsCollector: ", exc_info=True)

    @classmethod
    def initialize(cls, service_name="magic-apron-assistant"):
        """Initialize metrics collector."""
        if cls._initialized:
            logger.info("MetricsCollector already initialized, skipping")
            return

        cls.metrics_measurement_map = {}
        cls.UUID = uuid.uuid4().hex
        cls.service_name = service_name
        cls._request_contexts = {}

        try:
            # Get the meter and initialize our metrics
            cls.set_gcp_metric_meter_provider()
            cls.initialize_metric_meters()

            # Set initial values for all metrics to ensure they have valid values
            cls.set_initial_metric_values()

            cls._initialized = True
            logger.info("MetricsCollector initialized successfully")
        except Exception as e:
            logger.exception("Failed to initialize MetricsCollector: ", exc_info=True)

    @classmethod
    def initialize_metric_meters(cls):
        try:
            # Get environment using the reliable helper method
            env = ConfigurationManagerUtils.get_environment()

            if os.getenv("ENV") == "LOCAL":
                env = "LOCAL"

            # Log the detected environment for debugging
            logger.info(f"Using environment '{env}' for metrics")

            # Include environment in metric prefix for better separation
            metric_prefix = f"custom.googleapis.com/magic_apron_assistant/{env}"

            # Define a request counter metric
            cls.metrics_measurement_map['request_counter'] = cls.opentelemetry_meter.create_counter(
                name=f"{metric_prefix}/api_requests_total",
                description="Magic Apron Assistant - Number of requests",
                unit="1",
            )

            # Define a 2xx response counter metric
            cls.metrics_measurement_map['2xx_counter'] = cls.opentelemetry_meter.create_counter(
                name=f"{metric_prefix}/api_requests_2xx",
                description="Magic Apron Assistant - Number of 2xx requests",
                unit="1",
            )

            # Define a 4xx error counter metric
            cls.metrics_measurement_map['4xx_counter'] = cls.opentelemetry_meter.create_counter(
                name=f"{metric_prefix}/api_requests_4xx",
                description="Magic Apron Assistant - Number of 4xx requests",
                unit="1",
            )

            # Define a 5xx error counter metric
            cls.metrics_measurement_map['5xx_counter'] = cls.opentelemetry_meter.create_counter(
                name=f"{metric_prefix}/api_requests_5xx",
                description="Magic Apron Assistant - Number of 5xx requests",
                unit="1",
            )

            # Define a gauge to record request latency
            cls.metrics_measurement_map['request_latency'] = cls.opentelemetry_meter.create_gauge(
                name=f"{metric_prefix}/api_requests_latency",
                description="Magic Apron Assistant - Request latency in milliseconds",
                unit="ms",
            )

            # Log the metrics that were initialized
            for name in cls.metrics_measurement_map:
                logger.info(f"Initialized metric: {name}")

        except Exception as e:
            logger.exception("Error in initialize_metric_meters:", exc_info=True)
            raise

    @classmethod
    def set_initial_metric_values(cls):
        """Set initial values for all metrics to ensure they have valid values before export."""
        try:
            # Set initial values for gauges
            if 'request_latency' in cls.metrics_measurement_map:
                cls.metrics_measurement_map.get('request_latency').set(0.0)

            # Add initial counts to counters
            if 'request_counter' in cls.metrics_measurement_map:
                cls.metrics_measurement_map.get('request_counter').add(0)

            if '2xx_counter' in cls.metrics_measurement_map:
                cls.metrics_measurement_map.get('2xx_counter').add(0)

            if '4xx_counter' in cls.metrics_measurement_map:
                cls.metrics_measurement_map.get('4xx_counter').add(0)

            if '5xx_counter' in cls.metrics_measurement_map:
                cls.metrics_measurement_map.get('5xx_counter').add(0)

            logger.info("Initial values set for all metrics")
        except Exception as e:
            logger.exception("Error setting initial metric values:", exc_info=True)



    @classmethod
    def set_gcp_metric_meter_provider(cls):
        # Get the meter that was already set up by SetupOpenTelemetry
        try:
            # Use the get_meter function from SetupOpenTelemetry
            cls.opentelemetry_meter = get_meter(name=f"{cls.service_name}/metrics")
            if not cls.opentelemetry_meter:
                raise Exception("Failed to get meter from OpenTelemetry setup")
            logger.info("Successfully got meter from OpenTelemetry setup")
        except Exception as e:
            logger.exception("Error getting meter in MetricsCollector:", exc_info=True)
            raise

    @classmethod
    @metrics_circuit
    async def record_task_latency(cls, latency, attributes=None):
        """Records latency metrics with optional attributes."""
        try:
            # For async fire-and-forget pattern, we should avoid initialization here
            # as it would block the background task
            if not cls._initialized:
                logger.warning("MetricsCollector not initialized, metrics will be skipped")
                return

            # Ensure latency is a float
            float_latency = float(latency)

            if 'request_latency' in cls.metrics_measurement_map:
                if attributes:
                    cls.metrics_measurement_map.get('request_latency').set(float_latency, attributes)
                else:
                    cls.metrics_measurement_map.get('request_latency').set(float_latency)
                logger.debug(f"Recorded task latency: {float_latency} ms")
            else:
                logger.warning("MetricsCollector request_latency is not properly initialized")

        except Exception as e:
            logger.error(f"Error in record_task_latency: {str(e)}")

    @classmethod
    @metrics_circuit
    def record_request_context(cls, attributes=None):
        """
        Store request context without incrementing counter.
        This enriches metrics with business attributes like page_type, device_type, etc.
        """
        try:
            # Skip initialization check in background tasks
            if not cls._initialized:
                return

            if not attributes:
                return

            # Store context by path for later use
            path = attributes.get('path') or attributes.get('endpoint', 'unknown')
            cls._request_contexts[path] = attributes

            logger.debug(f"Stored rich request context for path: {path}")
            return True
        except Exception as e:
            logger.error(f"Error in record_request_context: {str(e)}")

    @classmethod
    @metrics_circuit
    def record_latency_metrics(cls, latency, attributes=None):
        """Record latency metrics with optional attributes."""
        try:
            # Skip initialization check in background tasks
            if not cls._initialized:
                return

            if 'request_latency' in cls.metrics_measurement_map:
                # Ensure latency is a float
                float_latency = float(latency)

                # Enhance attributes with environment information if available
                enhanced_attributes = {}
                if attributes:
                    enhanced_attributes.update(attributes)

                    # Try to enrich with stored context if available
                    path = attributes.get('path', 'unknown')
                    if path in cls._request_contexts:
                        business_context = cls._request_contexts.get(path)
                        # Only copy business attributes we don't already have
                        for key, value in business_context.items():
                            if key not in enhanced_attributes and key not in ['path', 'environment', 'project',
                                                                              'region']:
                                enhanced_attributes[key] = value

                # Add environment attributes from ConfigurationManagerUtils if available
                if hasattr(ConfigurationManagerUtils,
                           'environment_details') and ConfigurationManagerUtils.environment_details:
                    enhanced_attributes['environment'] = ConfigurationManagerUtils.environment_details

                if hasattr(ConfigurationManagerUtils, 'project_name') and ConfigurationManagerUtils.project_name:
                    enhanced_attributes['project'] = ConfigurationManagerUtils.project_name

                if hasattr(ConfigurationManagerUtils, 'region') and ConfigurationManagerUtils.region:
                    enhanced_attributes['region'] = ConfigurationManagerUtils.region

                # Set the metric with enhanced attributes
                if enhanced_attributes:
                    cls.metrics_measurement_map.get('request_latency').set(float_latency, enhanced_attributes)
                else:
                    cls.metrics_measurement_map.get('request_latency').set(float_latency)

                logger.debug(f"Recorded request latency: {float_latency} ms")
            else:
                logger.warning("Request latency metric not initialized")
        except Exception as e:
            # Log but don't propagate to avoid breaking the application
            logger.error(f"Error in record_latency_metrics: {str(e)}")

    @classmethod
    @metrics_circuit
    def record_request_count_metrics(cls, attributes=None):
        """Record request count metrics with optional attributes."""
        try:
            # Skip initialization check in background tasks
            if not cls._initialized:
                return

            if 'request_counter' in cls.metrics_measurement_map:
                # Get path for context lookup
                path = attributes.get('path', 'unknown') if attributes else 'unknown'

                # Enhance with business context if available
                enhanced_attributes = {}
                if attributes:
                    enhanced_attributes.update(attributes)

                # Add business attributes if we have them stored
                if path in cls._request_contexts:
                    business_context = cls._request_contexts.get(path)
                    # Only copy business attributes we don't already have
                    for key, value in business_context.items():
                        if key not in enhanced_attributes and key not in ['path', 'environment', 'project', 'region']:
                            enhanced_attributes[key] = value

                # Explicitly use integer 1
                if enhanced_attributes:
                    cls.metrics_measurement_map.get('request_counter').add(1, enhanced_attributes)
                else:
                    cls.metrics_measurement_map.get('request_counter').add(1)

                logger.debug(f"Recorded request count with attributes: {enhanced_attributes}")
            else:
                logger.warning("Request counter metric not initialized")
        except Exception as e:
            logger.error(f"Error in record_request_count_metrics: {str(e)}")

    @classmethod
    @metrics_circuit
    def record_2xx_count_metrics(cls, attributes=None):
        """Record 2xx status code metrics with optional attributes."""
        try:
            # Skip initialization check in background tasks
            if not cls._initialized:
                return

            if '2xx_counter' in cls.metrics_measurement_map:
                # Get path for context lookup
                path = attributes.get('path', 'unknown') if attributes else 'unknown'

                # Enhance with business context if available
                enhanced_attributes = {}
                if attributes:
                    enhanced_attributes.update(attributes)

                # Add business attributes if we have them stored
                if path in cls._request_contexts:
                    business_context = cls._request_contexts.get(path)
                    # Only copy business attributes we don't already have
                    for key, value in business_context.items():
                        if key not in enhanced_attributes and key not in ['path', 'environment', 'project', 'region']:
                            enhanced_attributes[key] = value

                # Explicitly use integer 1
                if enhanced_attributes:
                    cls.metrics_measurement_map.get('2xx_counter').add(1, enhanced_attributes)
                else:
                    cls.metrics_measurement_map.get('2xx_counter').add(1)

                logger.debug("Recorded 2xx response")
            else:
                logger.warning("2xx counter metric not initialized")
        except Exception as e:
            logger.error(f"Error in record_2xx_count_metrics: {str(e)}")

    @classmethod
    @metrics_circuit
    def record_4xx_error_count_metrics(cls, attributes=None):
        """Record 4xx status code metrics with optional attributes."""
        try:
            # Skip initialization check in background tasks
            if not cls._initialized:
                return

            if '4xx_counter' in cls.metrics_measurement_map:
                # Get path for context lookup
                path = attributes.get('path', 'unknown') if attributes else 'unknown'

                # Enhance with business context if available
                enhanced_attributes = {}
                if attributes:
                    enhanced_attributes.update(attributes)

                # Add business attributes if we have them stored
                if path in cls._request_contexts:
                    business_context = cls._request_contexts.get(path)
                    # Only copy business attributes we don't already have
                    for key, value in business_context.items():
                        if key not in enhanced_attributes and key not in ['path', 'environment', 'project', 'region']:
                            enhanced_attributes[key] = value

                # Explicitly use integer 1
                if enhanced_attributes:
                    cls.metrics_measurement_map.get('4xx_counter').add(1, enhanced_attributes)
                else:
                    cls.metrics_measurement_map.get('4xx_counter').add(1)

                logger.debug("Recorded 4xx response")
            else:
                logger.warning("4xx counter metric not initialized")
        except Exception as e:
            logger.error(f"Error in record_4xx_error_count_metrics: {str(e)}")

    @classmethod
    @metrics_circuit
    def record_5xx_error_count_metrics(cls, attributes=None):
        """Record 5xx status code metrics with optional attributes."""
        try:
            # Skip initialization check in background tasks
            if not cls._initialized:
                return

            if '5xx_counter' in cls.metrics_measurement_map:
                # Get path for context lookup
                path = attributes.get('path', 'unknown') if attributes else 'unknown'

                # Enhance with business context if available
                enhanced_attributes = {}
                if attributes:
                    enhanced_attributes.update(attributes)

                # Add business attributes if we have them stored
                if path in cls._request_contexts:
                    business_context = cls._request_contexts.get(path)
                    # Only copy business attributes we don't already have
                    for key, value in business_context.items():
                        if key not in enhanced_attributes and key not in ['path', 'environment', 'project', 'region']:
                            enhanced_attributes[key] = value

                # Explicitly use integer 1
                if enhanced_attributes:
                    cls.metrics_measurement_map.get('5xx_counter').add(1, enhanced_attributes)
                else:
                    cls.metrics_measurement_map.get('5xx_counter').add(1)

                logger.debug("Recorded 5xx response")
            else:
                logger.warning("5xx counter metric not initialized")
        except Exception as e:
            logger.error(f"Error in record_5xx_error_count_metrics: {str(e)}")