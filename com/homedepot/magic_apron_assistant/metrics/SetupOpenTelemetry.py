import os
import logging
import random
from google.auth.exceptions import DefaultCredentialsError

from opentelemetry import metrics, trace
from openinference.instrumentation.google_adk import GoogleADKInstrumentor
from openinference.instrumentation import TraceConfig
from opentelemetry.instrumentation.grpc import GrpcInstrumentorClient
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.propagate import set_global_textmap
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader, ConsoleMetricExporter
from opentelemetry.exporter.cloud_monitoring import CloudMonitoringMetricsExporter
from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_NAMESPACE, SERVICE_INSTANCE_ID, \
    CLOUD_AVAILABILITY_ZONE
from opentelemetry.resourcedetector.gcp_resource_detector import GoogleCloudResourceDetector
from opentelemetry.sdk.resources import get_aggregated_resources
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.metrics.ServiceAttributeProcessor import ServiceAttributeProcessor
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator

logger = logging.getLogger(__name__)


async def setup_opentelemetry(tracing_enabled=True):
    """
    Setup OpenTelemetry metrics instrumentation with optimized settings for Google Cloud Monitoring.
    Uses all available configuration from ConfigurationManagerUtils.
    """
    try:
        # Check if we're running locally
        is_local = os.getenv("ENV") == "LOCAL"
        logger.info(f"Setting up OpenTelemetry in {'LOCAL' if is_local else 'CLOUD'} environment")

        # Get project and environment details from ConfigurationManagerUtils
        project_id = ConfigurationManagerUtils.project_name
        region = ConfigurationManagerUtils.region

        if is_local:
            env = "LOCAL"
        else:
            env = ConfigurationManagerUtils.environment_details

        # Get additional configuration
        config = ConfigurationManagerUtils.get_configuration_details() or {}
        gcp_config = config.get('gcp', {})

        # Use configuration values or fallbacks
        if not project_id:
            project_id = gcp_config.get('project', "hd-srch-dev")
            logger.warning(
                f"Project ID not available from ConfigurationManagerUtils. Using fallback: {project_id}")

        if not region:
            region = "us-central1"
            logger.warning(
                f"Region not available from ConfigurationManagerUtils. Using fallback: {region}")

        if not env:
            env = "dev"
            logger.warning(
                f"Environment not available from ConfigurationManagerUtils. Using fallback: {env}")

        # Service name based on environment and config
        langchain_config = config.get('langchain', {})
        service_name = langchain_config.get('project_name', f"magic-apron-assistant-{env}")

        logger.info(f"Using project ID: {project_id} for environment: {env} in region: {region}")

        # Create resource with service information
        resource = create_resource(is_local, service_name, env, project_id)

        # Set up metrics with appropriate exporter based on environment
        setup_metrics(resource, project_id, is_local, service_name, env)

        if tracing_enabled:
            await setup_tracing(resource=resource, project_id=project_id, is_local=is_local, service_name=service_name, env=env)

        logger.info(f"OpenTelemetry metrics and tracing successfully initialized for {service_name}")
    except Exception as e:
        logger.exception(f"Failed to initialize OpenTelemetry: {e}")
        logger.warning("Continuing without OpenTelemetry metrics instrumentation")


def create_resource(is_local, service_name, env, project_id):
    """
    Create VM instance resource type for metrics with robust instance identification
    Utilizes all available fields from ConfigurationManagerUtils
    """
    try:
        # Get region from ConfigurationManagerUtils if available
        region = ConfigurationManagerUtils.region if ConfigurationManagerUtils.region else "us-central1"

        # Try to detect GCP resources first
        detected_resource = None
        if not is_local:
            try:
                detected_resource = get_aggregated_resources([GoogleCloudResourceDetector(raise_on_error=False)])
                logger.info(
                    f"Auto-detected resource type: {detected_resource.attributes.get('cloud.platform', 'unknown')}")
            except Exception as e:
                logger.warning(f"Resource detection failed: {e}")

        # Get instance metadata (either from detected resource or directly)
        instance_id = None
        zone = None

        if detected_resource and 'gcp.compute.instance.id' in detected_resource.attributes:
            instance_id = detected_resource.attributes['gcp.compute.instance.id']
            zone = detected_resource.attributes.get('cloud.availability_zone', 'unknown')
        else:
            # Try to get metadata directly
            try:
                import requests
                headers = {"Metadata-Flavor": "Google"}
                instance_id_resp = requests.get(
                    "http://metadata.google.internal/computeMetadata/v1/instance/id",
                    headers=headers, timeout=2
                )
                zone_resp = requests.get(
                    "http://metadata.google.internal/computeMetadata/v1/instance/zone",
                    headers=headers, timeout=2
                )

                if instance_id_resp.status_code == 200:
                    instance_id = instance_id_resp.text
                if zone_resp.status_code == 200:
                    zone = zone_resp.text.split('/')[-1]  # Extract zone from path
            except Exception as e:
                logger.warning(f"Failed to get metadata directly: {e}")

        # If we still don't have instance_id, use fallbacks
        if not instance_id:
            instance_id = os.environ.get("INSTANCE_ID", f"instance-{os.getpid()}")
        if not zone:
            # Use region from ConfigurationManagerUtils to determine fallback zone
            zone = f"{region}-a"

            # Get additional metadata from configuration if available
        config_details = ConfigurationManagerUtils.get_configuration_details() or {}
        gcp_config = config_details.get('gcp', {})
        langchain_config = config_details.get('langchain', {})

        # Create a more comprehensive service namespace
        service_namespace = f"homedepot.{env}.magic_apron_assistant"

        # Get langchain project name if configured
        langchain_project = langchain_config.get('project_name', f"magic-apron-assistant-{env}")

        # Force GCE instance resource type
        resource_attributes = {
            # Use explicit GCE instance resource type
            "cloud.platform": "gcp_compute_engine",
            "cloud.provider": "gcp",
            "host.id": instance_id,
            CLOUD_AVAILABILITY_ZONE: zone,
            "cloud.region": region,
            "cloud.account.id": project_id,
            "gcp.project.id": project_id,
            SERVICE_NAME: service_name,
            SERVICE_NAMESPACE: service_namespace,
            "deployment.environment": env,
            SERVICE_INSTANCE_ID: instance_id,

            # Additional attributes from configuration
            "service.langchain.project": langchain_project,
            "service.version": os.environ.get("SERVICE_VERSION", "1.0.0"),
        }

        logger.info(f"Creating resource with attributes: {resource_attributes}")
        return Resource.create(resource_attributes)

    except Exception as e:
        logger.exception(f"Error creating resource: {e}")
        # Return a minimal resource as fallback
        return Resource.create({
            SERVICE_NAME: service_name,
            SERVICE_NAMESPACE: "homedepot.magic_apron_assistant"
        })


def setup_metrics(resource, project_id, is_local=False, service_name="magic-apron-assistant", env="dev"):
    """
    Set up OpenTelemetry metrics with appropriate exporter based on environment.
    Optimized for Google Cloud Monitoring rate limits.
    """
    try:
        readers = []

        # For local development, use console exporter as default
        if is_local and os.getenv("USE_CONSOLE_METRICS", "false").lower() == "true":
            # Add console exporter for local development
            console_reader = PeriodicExportingMetricReader(
                ConsoleMetricExporter(),
                export_interval_millis=10000  # Export every 10 seconds
            )
            readers.append(console_reader)
            logger.info("Added console metrics exporter for local development")

        # Try to set up Cloud Monitoring exporter (may fail locally due to auth)
        try:
            # Check if we need to skip cloud export in local mode
            if is_local and os.getenv("SKIP_CLOUD_METRICS", "true").lower() == "true":
                logger.info("Skipping Cloud Monitoring exporter in local environment")
            else:
                # Explicitly get credentials for better error handling
                import google.auth
                try:
                    credentials, detected_project = google.auth.default()
                    logger.info(f"Using Google Cloud credentials for project: {detected_project}")

                    # Configure Cloud Monitoring exporter with add_unique_identifier
                    # This helps avoid rate limiting in multi-instance deployments
                    add_unique_id = not is_local  # Only needed in cloud environments

                    cloud_monitoring_exporter = CloudMonitoringMetricsExporter(
                        project_id=project_id,
                        add_unique_identifier=add_unique_id,
                    )

                    # Get configured export interval with jitter
                    # Base interval in milliseconds (from environment or default)
                    base_interval = int(os.getenv("METRICS_EXPORT_INTERVAL_MS", "300000"))  # 5 min default

                    # Add jitter (±60 seconds) to prevent synchronized exports in multi-instance deployments
                    jitter = random.randint(-60000, 60000) if not is_local else 0

                    # Cloud Monitoring allows only one write per 5 seconds per unique metric tuple
                    # Ensure minimum 10 seconds, recommended 5 minutes with jitter
                    export_interval = max(10000, base_interval + jitter)

                    logger.info(f"Cloud Monitoring metrics export interval: {export_interval / 1000:.1f} seconds")

                    cloud_monitoring_reader = PeriodicExportingMetricReader(
                        exporter=cloud_monitoring_exporter,
                        export_interval_millis=export_interval
                    )
                    readers.append(cloud_monitoring_reader)
                    logger.info(f"Added Google Cloud Monitoring exporter for project: {project_id}")

                except DefaultCredentialsError as e:
                    logger.warning(f"Cloud credentials not available: {e}")
                    if is_local:
                        logger.info("This is expected in local development without gcloud auth")
                    else:
                        logger.error("Missing credentials in cloud environment!")

        except Exception as e:
            logger.exception(f"Failed to initialize Cloud Monitoring exporter: {e}")

        # Create meter provider with configured readers
        if readers:
            meter_provider = MeterProvider(
                resource=resource,
                metric_readers=readers
            )
            metrics.set_meter_provider(meter_provider)
            logger.info("Meter provider initialized with %d readers", len(readers))
        else:
            # Create a no-op meter provider as fallback
            meter_provider = MeterProvider(resource=resource)
            metrics.set_meter_provider(meter_provider)
            logger.warning("No metric readers configured. Metrics will be collected but not exported.")

    except Exception as e:
        logger.exception(f"Failed to set up metrics: {e}")
        # Set a no-op meter provider to prevent errors
        meter_provider = MeterProvider(resource=resource)
        metrics.set_meter_provider(meter_provider)

async def setup_tracing(resource, project_id, is_local=False, service_name="magic-apron-assistant", env="dev"):
    """
    Configure OpenTelemetry tracing with appropriate exporters based on environment.
    Optimized for Google Cloud Trace with dynamic configuration support.
    """
    try:
        # Import the custom sampler
        from com.homedepot.magic_apron_assistant.metrics.DynamicConfigSampler import ParentBasedDynamicSampler

        # Create a custom sampler that checks the live configuration
        # Use ParentBasedDynamicSampler for better distributed tracing support
        if is_local:
            dynamic_sampler = ParentBasedDynamicSampler(FeatureSwitch.GCP_TRACE_ENABLED)
        else:
            dynamic_sampler = ParentBasedDynamicSampler(FeatureSwitch.GCP_TRACE_ENABLED)

        # Create a tracer provider with the resource and custom sampler
        tracer_provider = TracerProvider(
            resource=resource,
            sampler=dynamic_sampler  # Use our dynamic sampler
        )

        # Add service attribute processor to automatically add service.name to all spans
        service_processor = ServiceAttributeProcessor(service_name=service_name, environment=env)
        tracer_provider.add_span_processor(service_processor)
        logger.info(f"Added ServiceAttributeProcessor for service={service_name}")
        
        config = ConfigurationManagerUtils.get_configuration_details()

        async def add_langsmith_exporter():
            """Add LangSmith OTLP exporter for full trace data."""
            try:

                if not await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.LANGSMITH_TRACE_ENABLED):
                    return

                # Get LangSmith config from ConfigurationManagerUtils
                langsmith_config = config.get('langsmith', {}) if config else {}

                # Get endpoint from config, fallback to environment variable
                langsmith_endpoint = langsmith_config.get('otel_endpoint') or os.getenv('LANGSMITH_OTEL_ENDPOINT')
                if not langsmith_endpoint:
                    logger.warning("LangSmith OTEL endpoint not configured. Skipping LangSmith exporter.")
                    return

                # Get API key from config (loaded from Secret Manager) or environment variable
                langsmith_api_key = langsmith_config.get('api_key') or os.getenv('LANGSMITH_API_KEY')
                if not langsmith_api_key:
                    logger.warning("LangSmith API key not configured. Skipping LangSmith exporter.")
                    return

                # Get project name from config or use default
                langsmith_project = langsmith_config.get('project_name')

                otlp_exporter = OTLPSpanExporter(
                    endpoint=langsmith_endpoint,
                    headers={
                        "x-api-key": langsmith_api_key,
                        "Langsmith-Project": langsmith_project
                    }
                )
                langsmith_processor = BatchSpanProcessor(otlp_exporter)
                tracer_provider.add_span_processor(langsmith_processor)
                logger.info(
                    f"Added LangSmith exporter for project: {langsmith_project} at endpoint: {langsmith_endpoint}")
            except Exception as e:
                logger.warning(f"Could not initialize LangSmith exporter: {e}")

        await add_langsmith_exporter()

        def add_gcp_exporter():
            try:
                raw_gcp_exporter = CloudTraceSpanExporter(project_id=project_id)
                tracer_provider.add_span_processor(BatchSpanProcessor(raw_gcp_exporter))
                logger.info(f"Added Google Cloud Trace exporter for project: {project_id}")
            except Exception as e:
                logger.warning(f"Could not initialize Cloud Trace exporter: {e}")


        if is_local:
            if os.getenv("OTEL_LOCAL_SKIP_CLOUD_TRACE", "false").lower() != "true":
                add_gcp_exporter()

            if os.getenv("OTEL_LOCAL_CONSOLE_EXPORTER", "false").lower() == "true":
                console = ConsoleSpanExporter()
                tracer_provider.add_span_processor(BatchSpanProcessor(console))
                logger.info("Added console tracer exporter for local development")
        else:
            # In Cloud, always add it
            add_gcp_exporter()

        # Set the global tracer provider
        trace.set_tracer_provider(tracer_provider)

        # Configure propagators for distributed tracing
        # This allows trace context to flow through service boundaries
        set_global_textmap(TraceContextTextMapPropagator())

        HTTPXClientInstrumentor().instrument()
        GrpcInstrumentorClient().instrument()
        adk_trace_config = TraceConfig( # Allows capturing message content and metadata in inputs
            hide_input_messages=True,
            hide_output_messages=True,
        )
        GoogleADKInstrumentor().instrument(config=adk_trace_config)

        # ADK 1.28.1 fix: Prevent gen_ai.operation.name from leaking onto openinference spans.
        # ADK's _use_native_generate_content_span_stable_semconv uses the _PassthroughTracer
        # (set by openinference) which yields the current span instead of creating a new one.
        try:
            from google.adk.telemetry import tracing as _adk_tracing
            _adk_tracing._set_common_generate_content_attributes = lambda *a, **kw: None
            logger.info("Patched ADK _set_common_generate_content_attributes to prevent gen_ai attribute leak")
        except Exception as e:
            logger.warning(f"Could not patch ADK generate_content attributes: {e}")

        logger.info("Tracing configured with dynamic configuration support")

        return tracer_provider

    except Exception as e:
        logger.exception(f"Failed to set up tracing: {e}")
        # Set a no-op tracer provider as fallback
        tracer_provider = TracerProvider(resource=resource)
        trace.set_tracer_provider(tracer_provider)
        return tracer_provider

def get_meter(name="magic_apron_assistant"):
    """
    Get a meter for manual metrics collection.
    """
    return metrics.get_meter(name)

def get_tracer(name="magic_apron_assistant"):
    """
    Get a tracer for manual span creation.
    """
    return trace.get_tracer(name)