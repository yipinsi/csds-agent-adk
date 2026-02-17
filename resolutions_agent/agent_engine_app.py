# Copyright 2025 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# mypy: disable-error-code="attr-defined,arg-type"
import logging
import os
from typing import Any, Optional

import click
import google.auth
import vertexai
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.artifacts import GcsArtifactService
from google.adk.models.llm_response import LlmResponse
from google.cloud import logging as google_cloud_logging
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider, export
from vertexai._genai.types import AgentEngine, AgentEngineConfig
from vertexai.agent_engines.templates.adk import AdkApp

from resolutions_agent.agent import root_agent
from resolutions_agent.utils.deployment import (
    parse_env_vars,
    print_deployment_success,
    write_deployment_metadata,
)
from resolutions_agent.utils.gcs import create_bucket_if_not_exists
from resolutions_agent.utils.tracing import CloudTraceLoggingSpanExporter
from resolutions_agent.utils.typing import Feedback
#from google.adk.plugins.bigquery_agent_analytics_plugin import BigQueryAgentAnalyticsPlugin, BigQueryLoggerConfig

class AgentEngineApp(AdkApp):
    def set_up(self) -> None:
        """Set up logging and tracing for the agent engine app."""
        super().set_up()
        '''
        # Force global location FIRST - before any Cloud client initialization
        os.environ["GOOGLE_CLOUD_LOCATION"] = "global"
                # Initialize Vertex AI AFTER instrumentation is set up
        vertexai.init(
            project=os.environ.get("GOOGLE_CLOUD_PROJECT"), 
            location="global"
        )
        '''
        # CRITICAL: Set up TracerProvider FIRST before any instrumentation
        logging.basicConfig(level=logging.INFO)
        logging_client = google_cloud_logging.Client()
        self.logger = logging_client.logger(__name__)

        current_provider = trace.get_tracer_provider()
        
        # If it's a NoOp or we need to ensure it's our SDK provider
        if not isinstance(current_provider, TracerProvider):
            provider = TracerProvider()
            trace.set_tracer_provider(provider)
        else:
            provider = current_provider

        processor = export.BatchSpanProcessor(
            CloudTraceLoggingSpanExporter(
                project_id=os.environ.get("GOOGLE_CLOUD_PROJECT"),
                debug=True,
            )
        )
        provider.add_span_processor(processor)

        #Telemetry Instrumentation
        # CRITICAL: Instrument BEFORE initializing VertexAI or GenAI SDKs
        try:
            from opentelemetry.instrumentation.google_genai import GoogleGenAiSdkInstrumentor
            from opentelemetry.instrumentation.vertexai import VertexAIInstrumentor

            GoogleGenAiSdkInstrumentor().instrument()
            VertexAIInstrumentor().instrument(
                enrich_tokens=True, 
                set_status_on_exception=True
            )
            logging.info("GenAI/VertexAI Instrumentation successful.")
        except (ImportError, ModuleNotFoundError) as e:
            logging.warning(f"Telemetry instrumentation skipped: {e}")     
        

    def register_feedback(self, feedback: dict[str, Any]) -> None:
        """Collect and log feedback."""
        feedback_obj = Feedback.model_validate(feedback)
        self.logger.log_struct(feedback_obj.model_dump(), severity="INFO")

    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: LlmResponse
    ) -> Optional[LlmResponse]:
        """Log cache hit info."""
        if llm_response.usage_metadata:
            cached = llm_response.usage_metadata.cached_content_token_count or 0
            prompt = llm_response.usage_metadata.prompt_token_count or 0
            if cached > 0:
                hit_pct = (cached / prompt) * 100 if prompt > 0 else 0
                self.logger.log_struct({
                    "message": "CACHE HIT",
                    "cached_tokens": cached,
                    "prompt_tokens": prompt,
                    "cache_hit_percentage": round(hit_pct, 1),
                    "session_id": callback_context.session.id
                }, severity="INFO")
        return None

    def register_operations(self) -> dict[str, list[str]]:
        """Registers the operations of the Agent.

        Extends the base operations to include feedback registration functionality.
        """
        operations = super().register_operations()
        
        # Get existing default namespace operations and add our custom ones
        existing_default_ops = operations.get("", [])
        custom_ops = ["register_feedback", "async_stream_query", "async_create_session", "async_delete_session"]
        
        # Combine existing and new operations, avoiding duplicates
        all_default_ops = list(set(existing_default_ops + custom_ops))
        operations[""] = all_default_ops
        
        return operations


@click.command()
@click.option(
    "--project",
    default=None,
    help="GCP project ID (defaults to application default credentials)",
)
@click.option(
    "--location",
    default="us-central1",
    help="GCP region (defaults to us-central1)",
)
@click.option(
    "--agent-name",
    default="csds-resolutions-bot",
    help="Name for the agent engine",
)
@click.option(
    "--requirements-file",
    default=".requirements.txt",
    help="Path to requirements.txt file",
)
@click.option(
    "--extra-packages",
    multiple=True,
    default=["./resolutions_agent"],
    help="Additional packages to include",
)
@click.option(
    "--set-env-vars",
    default=None,
    help="Comma-separated list of environment variables in KEY=VALUE format",
)
@click.option(
    "--service-account",
    default=None,
    help="Service account email to use for the agent engine",
)
@click.option(
    "--staging-bucket-uri",
    default=None,
    help="GCS bucket URI for staging files (defaults to gs://{project}-agent-engine)",
)
@click.option(
    "--artifacts-bucket-name",
    default=None,
    help="GCS bucket name for artifacts (defaults to gs://{project}-agent-engine)",
)
def deploy_agent_engine_app(
    project: str | None,
    location: str,
    agent_name: str,
    requirements_file: str,
    extra_packages: tuple[str, ...],
    set_env_vars: str | None,
    service_account: str | None,
    staging_bucket_uri: str | None,
    artifacts_bucket_name: str | None,
) -> AgentEngine:
    """Deploy the agent engine app to Vertex AI."""

    logging.basicConfig(level=logging.INFO)

    # Parse environment variables if provided
    env_vars = parse_env_vars(set_env_vars)

    if not project:
        _, project = google.auth.default()
    if not staging_bucket_uri:
        staging_bucket_uri = f"gs://{project}-agent-engine"
    if not artifacts_bucket_name:
        artifacts_bucket_name = f"gs://{project}-agent-engine"
    create_bucket_if_not_exists(
        bucket_name=artifacts_bucket_name, project=project, location=location
    )
    create_bucket_if_not_exists(
        bucket_name=staging_bucket_uri, project=project, location=location
    )

    print("""
    ╔═══════════════════════════════════════════════════════════╗
    ║                                                           ║
    ║   🤖 DEPLOYING AGENT TO VERTEX AI AGENT ENGINE 🤖         ║
    ║                                                           ║
    ╚═══════════════════════════════════════════════════════════╝
    """)

    extra_packages_list = list(extra_packages)

    # Initialize vertexai client
    client = vertexai.Client(
        project=project,
        location=location,
    )
    vertexai.init(project=project, location=location)

    # Read requirements
    with open(requirements_file) as f:
        requirements = f.read().strip().split("\n")


    '''
    # BQ Plugin
    bq_logging_plugin = None
    if project is not None:
        bq_config = BigQueryLoggerConfig(
            enabled=True,
            gcs_bucket_name=staging_bucket_uri, # Enable GCS offloading for multimodal content
            log_multi_modal_content=False,
            max_content_length=500 * 1024, # 500 KB limit for inline text
            batch_size=10, # Default is 1 for low latency, increase for high throughput
            shutdown_timeout=10.0
        )

        bq_logging_plugin = BigQueryAgentAnalyticsPlugin(
            project_id=project,
            dataset_id="ccxchat",
            table_id="agent_events_v2", # default table name is agent_events_v2
            config=bq_config,
            location="global"  # Must match GOOGLE_CLOUD_LOCATION and Agent Engine location
        ) 
    '''

    agent_engine = AgentEngineApp(
        agent=root_agent,
        enable_tracing=True,
        context_cache_config=ContextCacheConfig(
            min_tokens=4000,
            ttl_seconds=10800,
            cache_intervals=100,
        ),
        #plugins=[bq_logging_plugin] if bq_logging_plugin else [],
        artifact_service_builder=lambda: GcsArtifactService(
            bucket_name=artifacts_bucket_name
        ),
    )

    env_vars["GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY"] = "true" #Enables the underlying OTel exporter to Cloud Trace.
    env_vars["OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"] = "true" #Logs actual prompt/response text (for debugging).
    env_vars["ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS"] = "true"   # Attaches content/tokens to Trace Spans (for visualizers).
    env_vars["OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED"] = "true" #Links your custom logs to the AI traces.
    env_vars["OTEL_INSTRUMENTATION_VERTEXAI_ENRICH_TOKENS"] = "true"


    # Common configuration for both create and update operations
    labels: dict[str, str] = {}

    config = AgentEngineConfig(
        display_name=agent_name,
        description="",
        extra_packages=extra_packages_list,
        env_vars=env_vars,
        service_account=service_account,
        requirements=requirements,
        staging_bucket=staging_bucket_uri,
        labels=labels,
        gcs_dir_name=agent_name,
        min_instances=1,
        max_instances=10,
        resource_limits={"cpu": "4", "memory": "8Gi"},
        container_concurrency=9,
    )

    agent_config = {
        "agent": agent_engine,
        "config": config,
    }
    logging.info(f"Agent config: {agent_config}")

    # Check if an agent with this name already exists
    existing_agents = list(client.agent_engines.list())
    matching_agents = [
        agent
        for agent in existing_agents
        if agent.api_resource.display_name == agent_name
    ]

    if matching_agents:
        # Update the existing agent with new configuration
        logging.info(f"\n📝 Updating existing agent: {agent_name}")
        remote_agent = client.agent_engines.update(
            name=matching_agents[0].api_resource.name, **agent_config
        )
    else:
        # Create a new agent if none exists
        logging.info(f"\n🚀 Creating new agent: {agent_name}")
        remote_agent = client.agent_engines.create(**agent_config)

    write_deployment_metadata(remote_agent)
    print_deployment_success(remote_agent, location, project)

    return remote_agent


if __name__ == "__main__":
    deploy_agent_engine_app()
