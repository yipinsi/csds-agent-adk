# paint_agent/backend/product_utils.py

import logging
import asyncio
import json
import base64
import hmac
import hashlib
import time
import os
from typing import List, Dict, Optional

import pandas as pd
import httpx

from com.homedepot.magic_apron_assistant.agents.paint_agent import (
    config,
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.config import get_magic_paint_env_value
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks

logger = logging.getLogger(__name__)


def _base64_url_encode(data: bytes) -> str:
    """Standard URL-safe Base64 encoding for JWT."""
    return (
        base64.b64encode(data)
        .decode("utf-8")
        .replace("=", "")
        .replace("+", "-")
        .replace("/", "_")
    )

def _generate_and_sign_token(api_key: str, client_key: str) -> str:
    """Generates the HMAC-SHA512 signed JWT for the SuperSKU API."""
    header = {"alg": "HS512", "typ": "JWT"}
    claims = {"iss": client_key, "iat": int(time.time())}

    encoded_header = _base64_url_encode(json.dumps(header).encode("utf-8"))
    encoded_claims = _base64_url_encode(json.dumps(claims).encode("utf-8"))

    token_body = f"{encoded_header}.{encoded_claims}"

    signature = hmac.new(
        api_key.encode("utf-8"), token_body.encode("utf-8"), hashlib.sha512
    ).digest()
    
    encoded_signature = _base64_url_encode(signature)
    
    return f"{token_body}.{encoded_signature}"

# --- Main Functions ---

async def get_paint_variations(parent_oms_id: str) -> pd.DataFrame:
    """
    Fetches all product variations (different sizes, sheens, brands) for a given
    base paint color product ID by calling the SuperSKU API with a valid JWT.
    """
    try:
        # Generate the auth token for this request
        api_key = get_magic_paint_env_value("SUPERSKU_API_KEY") or get_magic_paint_env_value("API_KEY")
        client_key = get_magic_paint_env_value("SUPERSKU_CLIENT_KEY") or get_magic_paint_env_value("CLIENT_KEY")
        
        if not api_key or not client_key:
            logger.error("API_KEY or CLIENT_KEY not found in environment variables")
            return pd.DataFrame()
            
        signed_token = _generate_and_sign_token(api_key, client_key)
        headers = {"Authorization": f"Bearer {signed_token}"}
        
        lifecycle = config.SUPERSKUAPI_LIFECYCLE
        url = f"https://product-api.hd-catalog-{lifecycle}.gcp.homedepot.com/relationships/supersku/v1/superskus/{parent_oms_id}"
        
        # NOTE: This API must be called with a synchronous client like `requests` or `httpx.Client`
        # if it does not support asyncio, or wrapped with `asyncio.to_thread`.
        # Assuming direct async call is possible for this example.
        response = await AsyncHttpClient.send_get_request(url, headers, {})
        data = response.json()
        
        records = []
        for super_sku in data.get("superSkus", []):
            for item in super_sku.get("items", []):
                product_id = item.get("productId")
                attributes = {attr['name']: attr['value'] for attr in item.get("variationKeys", [])}
                if attributes.get("Paint Type") == "Interior Paint":
                    records.append({
                        "product_id": product_id,
                        "brand": attributes.get("Brand Name"),
                        "sheen": attributes.get("Sheen"),
                        "container_size": attributes.get("Container Size"),
                    })
        return pd.DataFrame(records)

    except Exception as e:
        logger.error(f"Failed to get paint variations for parent OMS ID {parent_oms_id}", exc_info=True)
        return pd.DataFrame()


async def get_products_information(item_ids: List[str], store_id: str, delivery_zip: str) -> List[Dict]:
    """
    Fetches detailed information for a list of product item IDs in parallel.
    """
    if not item_ids:
        return []

    # async def get_single_product_info(item_id: str) -> Optional[Dict]:
    #     payload = {
    #         "query": config.PRODUCT_INFO_GRAPHQL_QUERY,
    #         "variables": {"itemId": item_id, "storeId": store_id, "zipCode": delivery_zip},
    #     }
    #     try:
    #         response = await AsyncHttpClient.post(config.PRODUCT_INFO_API_URL, config.PRODUCT_API_HEADERS, payload)

    #         raw_data = response.json()
    #         logger.info(f"RAW API RESPONSE for product {item_id}: {json.dumps(raw_data, indent=2)}")

    #         product_data = response.json().get("data", {}).get("product", {})
    #         if not product_data:
    #             return None
            
    #         images = product_data.get("media", {}).get("images", [])
    #         image_url = images[0]['url'].replace("<SIZE>", "300") if images else ""

    #         return {
    #             "omsId": item_id,
    #             "name": product_data.get("identifiers", {}).get("productLabel"),
    #             "brandName": product_data.get("identifiers", {}).get("brandName"),
    #             "price": product_data.get("pricing", {}).get("value"),
    #             "imageUrl": image_url,
    #             "averageRating": product_data.get("reviews", {}).get("ratingsReviews", {}).get("averageRating"),
    #             "totalReviews": product_data.get("reviews", {}).get("ratingsReviews", {}).get("totalReviews"),
    #         }
    #     except Exception as e:
    #         logger.error(f"Failed to fetch info for product {item_id}", exc_info=True)
    #         return None
    async def get_single_product_info(item_id: str) -> Optional[Dict]:
        payload = {
            "query": config.PRODUCT_INFO_GRAPHQL_QUERY,
            "variables": {"itemId": item_id, "storeId": "121", "zipCode": "30339"},
        }
        try:
            response = await AsyncHttpClient.fetch_data(config.PRODUCT_INFO_API_URL, payload, config.PRODUCT_API_HEADERS)
            product_data = response.json().get("data", {}).get("product", {})
            if not product_data:
                return None
            
            # --- CHANGE START ---
            # Safely access nested dictionary keys to prevent AttributeErrors
            images = product_data.get("media", {}).get("images", [])
            image_url = images[0]['url'].replace("<SIZE>", "300") if images else ""

            reviews_data = product_data.get("reviews", {}) or {}
            ratings_reviews_data = reviews_data.get("ratingsReviews", {}) or {}

            return {
                "omsId": item_id,
                "name": product_data.get("identifiers", {}).get("productLabel"),
                "brandName": product_data.get("identifiers", {}).get("brandName"),
                "price": product_data.get("pricing", {}).get("value"),
                "imageUrl": image_url,
                "averageRating": ratings_reviews_data.get("averageRating"),
                "totalReviews": ratings_reviews_data.get("totalReviews"),
            }
            # --- CHANGE END ---
        except Exception as e:
            logger.error(f"Failed to fetch info for product {item_id}", exc_info=True)
            return None

    tasks = [AsyncUtilsTasks.run_async_task(get_single_product_info(pid)) for pid in item_ids]
    results = await AsyncUtilsTasks.run_async_tasks(tasks)
    return [res for res in results if res is not None]


async def get_tool_recommendations(anchor_product_id: str, store_id: str) -> List[Dict]:
    """
    Gets recommended tools (e.g., brushes, rollers) for a given paint product.
    """
    try:
        url = config.RECOMMENDATION_IRG_API_URL.format(oms_id=anchor_product_id, store_id=store_id)
        
        response = await AsyncHttpClient.get(url, headers={}, params={})
        irg_data = response.json()
        
        product_ids = [str(p['productId']) for p in irg_data.get("products", [])]
        if not product_ids:
            return []
            
        enriched_products = await get_products_information(product_ids, store_id, "30339") # Using default zip
        return enriched_products

    except Exception:
        logger.exception(f"Failed to get tool recommendations for anchor {anchor_product_id}", exc_info=True)
        return config.DEFAULT_IRG_TOOLS.get("products", []) # Use default from config
