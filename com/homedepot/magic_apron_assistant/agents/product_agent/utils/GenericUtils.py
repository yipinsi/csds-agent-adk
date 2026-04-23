import logging
import json
import base64
import hmac
import hashlib
import time
from typing import Optional
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.RecsGraphqlQueries import TAXONOMY_DETAILS
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import RETURN_POLICY_QUERY
from com.homedepot.magic_apron_assistant.utils.common_utils.VantageTokenManager import VantageTokenManager

logger = logging.getLogger(__name__)


@staticmethod
async def is_major_appliance(item_id):
    """
    Fetches product taxonomy details to determine if the product is an appliance.

    Args:
        item_id (str): The product's item ID.

    Returns:
        bool: True if the product is a major appliance, False otherwise.
    """
    try:

        ### addFeatureSwitch productClientOnlyProduct
        if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED) is False:
            logger.warning("Feature switch is disabled for productClientOnlyProduct")
            return False

        url = ConfigurationManagerUtils.get_service_url(service_name="productClientOnlyProduct")
        taxonomy_vars = {"itemId": str(item_id)}

        # Make the HTTP POST request to the GraphQL API
        response = await AsyncHttpClient.fetch_data(
            url=url,
            payload={
                "query": TAXONOMY_DETAILS,
                "variables": taxonomy_vars
            },
            headers=Constants.GRAPHQL_HEADERS
        )

        # Parse the JSON response
        response = response.json()

        if response.get("errors") or response.get("data", {}).get("product") is None:
            logger.warning(f"Product discontinued or error for item_id={item_id}")
            return None

        # Extract taxonomy breadcrumbs
        product_type = DataFormatUtils.safe_get(response, ["data", "product", "identifiers", "productType"], "")
        # Extract productLabel
        product_label = DataFormatUtils.safe_get(response, ["data", "product", "identifiers", "productLabel"], "")
        # Extract storeSkuNumber
        store_sku = DataFormatUtils.safe_get(response, ["data","product", "identifiers", "storeSkuNumber"], "")
        # Extract specialOrderSku
        special_order_sku = DataFormatUtils.safe_get(response, ["data", "product", "identifiers", "specialOrderSku"],
                         "")
        # Extract model number
        model_number = DataFormatUtils.safe_get(response, ["data", "product", "identifiers", "modelNumber"], "")
        # Extract omsThdSku
        oms_thd_sku = DataFormatUtils.safe_get(response, ["data", "product", "identifiers", "omsThdSku"], "")

        return product_type == "MAJOR_APPLIANCE", product_label, store_sku, model_number, special_order_sku, oms_thd_sku

    except Exception:
        # Handle exceptions by returning False
        logger.exception("Exception in _check_if_appliance", exc_info=True)
        return None


async def get_item_returnability(oms_id: str, store_id: str, zip_code: str) -> Optional[str]:
    """
    Query GraphQL for per-item returnability text.
    Returns the raw string if present, else None.
    """
    try:
        url = ConfigurationManagerUtils.get_service_url("return-policy")
        variables = {"itemId": oms_id, "storeId": store_id, "zipCode": zip_code}
        resp = await AsyncHttpClient.fetch_data(
            url=url,
            payload={"query": RETURN_POLICY_QUERY, "variables": variables},
            headers=Constants.GRAPHQL_HEADERS,
        )
        data = resp.json()
        if isinstance(data, dict) and data.get("errors"):
            logger.warning("Return-policy GraphQL errors | oms_id=%s errors=%s", oms_id, data["errors"])
            return None

        return data.get("data", {}).get("product", {}).get("info", {}).get("returnable")
    except Exception:
        logger.exception("get_item_returnability failed | oms_id=%s", oms_id, exc_info=True)
        return None


@staticmethod
async def get_ffa_fulfillment(fulfillment_payload, standard_fulfillment_flag: bool):
    try:
        url = ConfigurationManagerUtils.get_service_url('ffa')
        headers = await VantageTokenManager.get_authentication_headers('ffa')
        if standard_fulfillment_flag:
            headers['enable-boss-bopis']='true'

        ffa_api_result = await AsyncHttpClient.fetch_data(
            url=url, payload=fulfillment_payload, headers=headers
        )
        fulfillment_results = ffa_api_result.json()
        return fulfillment_results
    except Exception:
        logger.warning("Error fetching FFA fulfillment details")
        return {}


@staticmethod
async def get_aisle_bay_info(store_id, store_sku):
    try:
        if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.AISLE_BAY_API_ENABLED) is False:
            logger.warning("Aisle bay API is disabled")
            return None

        base_url = ConfigurationManagerUtils.get_service_url(service_name="aisle-bay")

        # Path-based URL: /stores/{storeId}/aisle/bay/sku
        url = f"{base_url}/{store_id}/aisle/bay/sku"
        params = {"skuId": str(store_sku)}

        headers = await VantageTokenManager.get_authentication_headers("aisle-bay")

        response = await AsyncHttpClient.send_get_request(
            url=url,
            headers=headers,
            params=params
        )

        if response.status_code == 200:
            instore_location_data = response.json()
            return instore_location_data  # Returns the JSON response
        else:
            logger.info(f"GET request failed: {response.status_code}, {response.text}")
            return None
    except Exception as e:
        logger.error(f"Error fetching aisle bay info: {str(e)}", exc_info=True)
        return None