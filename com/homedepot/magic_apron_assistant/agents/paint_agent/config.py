# adk-paint-experience/paint_agent/config.py

import os
from typing import Dict, Optional

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import (
    ConfigurationManagerUtils,
)


def _get_magic_paint_env_value(key: str, default: Optional[str] = None) -> Optional[str]:
    # Ensure config is loaded so we can read from the service env block when available.
    if ConfigurationManagerUtils.config_data is None:
        try:
            ConfigurationManagerUtils.initialize()
        except Exception:
            # Fall back to env/defaults if initialization fails.
            pass
    config_data = ConfigurationManagerUtils.config_data or {}
    env_map = (
        config_data.get("services", {})
        .get("magic-paint-agent", {})
        .get("paint-env", {})
        or {}
    )
    if key in env_map and env_map[key] not in (None, ""):
        return env_map[key]
    return os.environ.get(key, default)

# Export for other paint agent modules to use
get_magic_paint_env_value = _get_magic_paint_env_value

SUPERSKUAPI_LIFECYCLE = "prod"

# --- Service Configuration ---
SERVICE_NAME = "adk-paint-agent"
MODEL_NAME = "gemini-2.5-flash"
TEMPERATURE = 0.5

# --- GCP Configuration ---
GCP_PROJECT_ID = _get_magic_paint_env_value("GCP_PROJECT_ID", "hd-srch-stage")
GCP_LOCATION = _get_magic_paint_env_value("GCP_LOCATION", "us-central1")

# --- BigTable Configuration ---
BIGTABLE_INSTANCE_ID = _get_magic_paint_env_value(
    "BIGTABLE_INSTANCE_ID", "datascience-ab-testing"
)

# Use the main MAA agent interaction table for unified logging
def _get_maa_bigtable_config(key: str, default: str) -> str:
    """Get BigTable config from main MAA configuration."""
    config_data = ConfigurationManagerUtils.config_data or {}
    return config_data.get("gcp", {}).get("bigtable", {}).get(key, default)

UNIFIED_AGENT_SESSIONS_TABLE_ID = _get_maa_bigtable_config(
    "agent_interaction_details_table", "maa_agent_interaction_details"
)
# Use existing column family from maa_agent_interaction_details table
PAINT_AGENT_COLUMN_FAMILY = _get_magic_paint_env_value(
    "PAINT_AGENT_COLUMN_FAMILY", "paint_agent"
)

# --- Google Cloud Storage Configuration ---
IMAGE_BUCKET_NAME = _get_magic_paint_env_value(
    "IMAGE_BUCKET_NAME", "maa-paint-experience-image-bucket-srch-stage"
)
GCS_IMAGE_PATH_TEMPLATE = _get_magic_paint_env_value(
    "GCS_IMAGE_PATH_TEMPLATE", "images/{user_id}/{session_id}/{image_uuid}.jpg"
)

# --- BigQuery Configuration
BIGQUERY_DATASET_ID = _get_magic_paint_env_value("BIGQUERY_DATASET_ID", "maa_paint_exp")
PAINT_CATALOG_TABLE = _get_magic_paint_env_value(
    "PAINT_CATALOG_TABLE", "paint_catalog_similar_colors"
)
PAINT_CATALOG_RECOMMENDATION_ROWS = int(
    _get_magic_paint_env_value("PAINT_CATALOG_RECOMMENDATION_ROWS", 1677)
)

# --- API Endpoints & Headers ---
SEARCH_RETRIEVAL_URL = "https://api.edge-pr.homedepot.com/search-retrieval/v1/search"
BROWSE_RETRIEVAL_URL = "https://api.edge-pr.homedepot.com/browse-retrieval/v1/browse"
PRODUCT_INFO_API_URL = "https://www.edge-pr.homedepot.com/federation-gateway/graphql"
INSTORE_LOCATION_API_URL = "https://api.edge-pr.homedepot.com/edge-service/aislebay"

# --- Roomvo Aperture API Configuration ---
ROOMVO_APERTURE_BASE_URL = None
ROOMVO_API_BASE_URL = None
ROOMVO_CONTENT_RENDERER_ENDPOINT = None
ROOMVO_ROOMS_PAINT_ENDPOINT = None
ROOMVO_VISITORS_ENDPOINT = None
ROOMVO_VENDOR_ID = None
ROOMVO_DEFAULT_SURFACE_TYPE = "wall"
ROOMVO_OUTPUT_FORMAT = "gcs_url"
ROOMVO_TIMEOUT_SECONDS = 30

def refresh_env_config():
    """Refreshes environment-driven configuration values."""
    global ROOMVO_APERTURE_BASE_URL, ROOMVO_API_BASE_URL, ROOMVO_CONTENT_RENDERER_ENDPOINT
    global ROOMVO_ROOMS_PAINT_ENDPOINT, ROOMVO_VISITORS_ENDPOINT, ROOMVO_VENDOR_ID

    ROOMVO_APERTURE_BASE_URL = _get_magic_paint_env_value(
        "ROOMVO_APERTURE_LEGACY_BASE", "https://www.roomvo.com/services/aperture/v1"
    )
    ROOMVO_API_BASE_URL = _get_magic_paint_env_value(
        "ROOMVO_APERTURE_API_BASE", "https://aperture.roomvo.com/v1"
    )
    ROOMVO_CONTENT_RENDERER_ENDPOINT = f"{ROOMVO_APERTURE_BASE_URL}/content_renderer_assets"
    ROOMVO_ROOMS_PAINT_ENDPOINT = f"{ROOMVO_API_BASE_URL}/rooms"
    ROOMVO_VISITORS_ENDPOINT = f"{ROOMVO_API_BASE_URL}/visitors"
    ROOMVO_VENDOR_ID = _get_magic_paint_env_value("ROOMVO_VENDOR_ID", "7e6f80e24af84fd0a150fb2dd1476340")

refresh_env_config()

# Roomvo access tokens are supplied via environment variables at runtime.
def get_roomvo_access_token() -> str:
    return (
        _get_magic_paint_env_value("ROOMVO_ACCESS_TOKEN")
        or _get_magic_paint_env_value("ACCESS_TOKEN")
        or _get_magic_paint_env_value("ROOMVO_API_KEY", "")
    )


def build_roomvo_headers(access_token: Optional[str] = None, content_type: Optional[str] = "application/json") -> Dict[str, str]:
    token = access_token or get_roomvo_access_token()
    if not token:
        raise ValueError("Roomvo access token is not configured. Set ACCESS_TOKEN or ROOMVO_ACCESS_TOKEN in the environment.")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers


PRODUCT_API_HEADERS = {
    "x-experience-name": "graphqlApi",
    "Content-Type": "application/json",
}

# --- GraphQL Queries ---
# Query to get essential product details
PRODUCT_INFO_GRAPHQL_QUERY = """
query productClientOnlyProduct($storeId: String, $zipCode: String, $itemId: String!) {
    product(itemId: $itemId) {
        fulfillment(storeId: $storeId, zipCode: $zipCode) {
            backordered
        }
        identifiers {
            brandName
            productLabel
            productType
            storeSkuNumber
        }
        pricing(storeId: $storeId) {
            value
            original
        }
        media {
            images {
                url
                sizes
            }
        }
        reviews {
            ratingsReviews {
                totalReviews
                averageRating
            }
        }
    }
}
"""

IN_STORE_UNAVAILABLE_FALLBACK_MESSAGE = "only available online"
