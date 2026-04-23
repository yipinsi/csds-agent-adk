import logging
from typing import Optional

from google.cloud import aiplatform
from google.cloud import aiplatform_v1

from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks

logger = logging.getLogger(__name__)


class VectorSearchConfig:
    """Configuration for Vertex AI vector search endpoints for product attribute relevance."""

    def __init__(self, region: Optional[str] = None):
        """
        Initialize configuration from ConfigurationManagerUtils.

        Args:
            region: The GCP region resolved at startup (from config service or metadata server).
                    When provided, the matching entry under search_token_opt.regions is used.
                    Falls back to the top-level location/sbert_endpoint_id when None or unmatched.
        """
        self._load_config(region)

    def _load_config(self, region: Optional[str]):
        """Load configuration from external config source and resolve dynamic endpoints."""
        try:
            attr_relevance_config = ConfigurationManagerUtils.config_data.get("search_token_opt", {})

            if not attr_relevance_config:
                logger.warning("No 'search_token_opt' configuration found. Vector search functionality will be disabled.")
                attr_relevance_config = {}

            regions = attr_relevance_config.get("regions", {})
            region_override = regions.get(region) if region else None

            if region_override:
                logger.info(f"Applying region-specific config for '{region}'.")
                self.LOCATION = region_override.get("location", region)
                sbert_endpoint_id = region_override.get("sbert_endpoint_id")
            else:
                self.LOCATION = attr_relevance_config.get("default_location", "us-central1")
                sbert_endpoint_id = attr_relevance_config.get("default_endpoint_id")

            self.PROJECT_NBR = attr_relevance_config.get("project_nbr")

            if self.PROJECT_NBR and self.LOCATION:
                aiplatform.init(project=self.PROJECT_NBR, location=self.LOCATION)

            if sbert_endpoint_id and self.PROJECT_NBR and self.LOCATION:
                self.EMBEDDING_ENDPOINT_NAME = (
                    f"projects/{self.PROJECT_NBR}/locations/{self.LOCATION}/endpoints/{sbert_endpoint_id}"
                )
                logger.info(f"Using direct sbert_endpoint_id: {self.EMBEDDING_ENDPOINT_NAME}")
            else:
                embedding_display_name = attr_relevance_config.get("SBERT_embedding_display_name")
                self.EMBEDDING_ENDPOINT_NAME = self._get_latest_endpoint_by_name(embedding_display_name)

            index_endpoint_display_name = attr_relevance_config.get("index_endpoint_display_name")
            self.INDEX_ENDPOINT_NAME, self.DEPLOYED_INDEX_ID = self._get_latest_index_endpoint_by_name(
                index_endpoint_display_name
            )

            self.NEIGHBOR_COUNT = attr_relevance_config.get("neigh_count", 10)
            self.SCORE_THRESHOLD = attr_relevance_config.get("score_threshold", 0.2)

        except Exception as e:
            logger.error(f"Failed to load VectorSearchConfig for search token optimization: {str(e)}")

    def _get_latest_endpoint_by_name(self, display_name: str) -> str:
        """Fetches the most recent standard Vertex AI endpoint by display name."""
        if not display_name:
            return None

        try:
            endpoints = aiplatform.Endpoint.list(
                filter=f'display_name="{display_name}"',
                order_by="update_time desc"
            )
            if endpoints:
                logger.info(f"Resolved embedding endpoint '{display_name}' to {endpoints[0].resource_name}")
                return endpoints[0].resource_name
            else:
                logger.warning(f"No endpoint found with display name: {display_name}")
                return None
        except Exception as e:
            logger.error(f"Error fetching endpoint {display_name}: {e}")
            return None

    def _get_latest_index_endpoint_by_name(self, display_name: str) -> tuple[str, str]:
        """Fetches the most recent Vertex AI Matching Engine Index Endpoint and its deployed Index ID."""
        if not display_name:
            return None, None

        try:
            index_endpoints = aiplatform.MatchingEngineIndexEndpoint.list(
                filter=f'display_name="{display_name}"',
            )

            if index_endpoints:
                index_endpoints.sort(key=lambda ep: ep.update_time, reverse=True)
                latest_endpoint = index_endpoints[0]
                endpoint_name = latest_endpoint.resource_name

                deployed_index_id = None
                if latest_endpoint.deployed_indexes:
                    deployed_index_id = latest_endpoint.deployed_indexes[0].id

                logger.info(
                    f"Resolved index endpoint '{display_name}' to {endpoint_name} "
                    f"(Deployed Index: {deployed_index_id})"
                )
                return endpoint_name, deployed_index_id
            else:
                logger.warning(f"No index endpoint found with display name: {display_name}")
                return None, None
        except Exception as e:
            logger.error(f"Error fetching index endpoint {display_name}: {e}")
            return None, None


async def setup_vector_search_async_client(config: VectorSearchConfig) -> aiplatform_v1.MatchServiceAsyncClient:
    """
    Set up an async authenticated gRPC client for Vertex AI Vector Search.

    Resolves the public endpoint domain name for the configured index endpoint and
    returns an async MatchServiceAsyncClient pointed at that endpoint.

    Args:
        config: VectorSearchConfig instance with a valid INDEX_ENDPOINT_NAME.

    Returns:
        aiplatform_v1.MatchServiceAsyncClient ready for async find_neighbors calls.

    Raises:
        ValueError: If the index endpoint does not have a public endpoint enabled.
    """
    def _get_public_domain():
        index_endpoint = aiplatform.MatchingEngineIndexEndpoint(
            index_endpoint_name=config.INDEX_ENDPOINT_NAME
        )
        return index_endpoint.public_endpoint_domain_name

    public_domain = await AsyncUtilsTasks.run_async_task_sync(_get_public_domain)

    if not public_domain:
        raise ValueError(
            f"Public endpoint not enabled for index endpoint {config.INDEX_ENDPOINT_NAME}."
        )

    return aiplatform_v1.MatchServiceAsyncClient(
        client_options={"api_endpoint": public_domain}
    )


class VectorSearchClientManager:
    """
    Singleton manager for the shared VectorSearchConfig and MatchServiceAsyncClient.

    Initialized once at app startup (when the feature switch is enabled). The refresh
    only rebuilds the config and async client when the deployed index ID has changed
    compared to what is currently cached — identical IDs are a no-op.
    """

    config: Optional[VectorSearchConfig] = None
    client: Optional[aiplatform_v1.MatchServiceAsyncClient] = None

    @classmethod
    async def initialize(cls, region: Optional[str] = None) -> None:
        """
        Check the feature switch, then build the config and async client.
        Safe to call multiple times — subsequent calls are no-ops if already initialized.

        Args:
            region: GCP region resolved by the caller (e.g. ConfigurationManagerUtils.region).
                    When provided, skips internal region detection entirely.
                    When None, falls back to _resolve_region() (metadata server → config service).
        """
        if not await RehubConfigOrchestrator.is_feature_switch_enabled_default_false(
            FeatureSwitch.SEARCH_TOKEN_OPTIMIZATION_ENABLED
        ):
            logger.info("VectorSearchClientManager: feature switch disabled — skipping initialization.")
            return

        await cls._build(region=region)

    @classmethod
    async def _resolve_region(cls) -> Optional[str]:
        """
        Fallback region resolution when no region is passed into initialize().
        Reads 'default_model_region' from the Rehub config service — its value is
        scoped to the region from which the config service call originates, so each
        regional deployment naturally receives its own region's value.
        Returns None if the key is not set, causing VectorSearchConfig to fall back
        to the top-level YAML location.
        """
        config_region = await RehubConfigOrchestrator.get_value_from_config_service(
            FeatureSwitch.DEFAULT_MODEL_REGION
        )
        if config_region:
            logger.info(f"VectorSearchClientManager: using region from config service: '{config_region}'")
            return config_region.strip()

        return None

    @classmethod
    async def _build(cls, region: Optional[str] = None) -> None:
        """Instantiate a fresh VectorSearchConfig and async client, replacing any existing ones."""
        logger.info("VectorSearchClientManager: building config and async client...")
        try:
            if region is None:
                region = await cls._resolve_region()
            new_config = VectorSearchConfig(region=region)
            new_client = await setup_vector_search_async_client(new_config)
            cls.config = new_config
            cls.client = new_client
            logger.info(
                f"VectorSearchClientManager: config and client ready "
                f"(region: {new_config.LOCATION}, deployed index: {new_config.DEPLOYED_INDEX_ID})."
            )
        except Exception as e:
            logger.error(f"VectorSearchClientManager: failed to build — {e}", exc_info=True)


