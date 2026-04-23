import ast
import logging
import json
from typing import Dict, Any

import polars as pl
import hmac
import hashlib
import base64
import time
import re
from com.homedepot.magic_apron_assistant.agents.common.configs import TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P
from com.homedepot.magic_apron_assistant.constants.Constants import SSKU_CLIENT_ID
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.VantageTokenManager import VantageTokenManager
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient

logger = logging.getLogger(__name__)


async def get_super_sku_child_data(item_id):
    """Fetches SuperSKU parent ID and retrieves all child SKUs."""
    try:
        API_KEY=ConfigurationManagerUtils.get_service_key(service_name="product-catalog")
        signed_token = await generate_and_sign_token(API_KEY , SSKU_CLIENT_ID)
        url = f"{ConfigurationManagerUtils.get_service_url('product-catalog')}{item_id}"
        headers = {"Authorization": f"Bearer {signed_token}"}

        response = await AsyncHttpClient.send_get_request(url, headers)
        json_response = response.json()

        is_super_sku = "superSku" in json_response.get("productIds", [{}])[0]
        parent_id = json_response.get("productIds", [{}])[0].get("superSku")
        logger.info(f"isSuperSku: {is_super_sku}, ParentID: {parent_id}")

        if is_super_sku and parent_id:
            return await get_child_detail(parent_id)
        return None
    except Exception as e:
        logger.error(f"Exception during SuperSKU call: {e}")
        return None


async def get_child_detail(super_skus_id):
    """Retrieves all child SKUs for a given SuperSKU Parent ID."""
    try:
        API_KEY = ConfigurationManagerUtils.get_service_key(service_name="product-catalog")
        signed_token = await generate_and_sign_token(API_KEY, SSKU_CLIENT_ID)
        url = f"{ConfigurationManagerUtils.get_service_url('super-sku')}{super_skus_id}"
        headers = {"Authorization": f"Bearer {signed_token}"}

        response = await AsyncHttpClient.send_get_request(url, headers)
        json_response = response.json()

        super_skus = json_response.get("superSkus", [])
        if not super_skus:
            logger.warning(f"No superSkus found for parent ID {super_skus_id}")
            return []

        return [
            {"product_id": int(item["productId"]), **{var["name"]: var["value"] for var in item["variationKeys"]}}
            for item in super_skus[0].get("items", [])
        ]

    except Exception as e:
        logger.error(f"Failed to fetch child SKUs for parent ID {super_skus_id}: {e}")
        return []


async def generate_ssku_response(ssku_llm_response: str, super_sku_child_data: list, store_id: str, store_zip: str):
    """Parses LLM response, filters DataFrame, checks availability, and builds final structured answer."""
    try:
        # Using Polars for better performance
        df = pl.DataFrame(super_sku_child_data)
        df = df.rename({col: clean_col_name(col) for col in df.columns})
        varying_cols = [
            col for col in df.columns
            if df.select(pl.col(col).n_unique()).item() > 1
        ]
        df = df.select(varying_cols)

        summary_answer, filter_condition = parse_gemini_output(ssku_llm_response)
        filtered_df = validate_and_apply_filter_condition(df, filter_condition)

        if filtered_df.is_empty():
            return {"summary_answer": f"{summary_answer}\n\nNo matching variants found.", "recommended_sku": []}

        top_5_pids = filtered_df.select(pl.col("product_id")).drop_nulls().unique().limit(5).to_series().to_list()

        payload = {
            "sellingLocation": store_id,
            "items": []
        }
        # Add items using a loop
        for c, pid in enumerate(top_5_pids):
            item = {
                "lineId": str(c + 1),
                "productId": str(pid),
                "quantity": 1,
                "localStore": store_id,
                "deliveryZipCode": store_zip
            }
            payload["items"].append(item)

        available_pids = await is_omsid_active_instock(payload)

        if not available_pids:
            return {"summary_answer": f"{summary_answer}\n\nBut all matching variants are out of stock."}

        return available_pids, summary_answer

    except Exception as e:
        logger.error(f"Error generating SuperSKU response: {e}")
        return {"summary_answer": "Error generating response.", "recommended_sku": []}


# === Utility Functions ===

async def generate_and_sign_token(api_key, client_key):
    """Generates signed JWT token for API authentication."""
    header = {"alg": "HS512", "typ": "JWT"}
    claims = {"iss": client_key, "iat": int(time.time())}

    encoded_header = base64_url_encode(json.dumps(header).encode('utf-8'))
    encoded_claims = base64_url_encode(json.dumps(claims).encode('utf-8'))
    token = f"{encoded_header}.{encoded_claims}"

    signature = hmac.new(api_key.encode('utf-8'), token.encode('utf-8'), hashlib.sha512).digest()
    encoded_signature = base64_url_encode(signature)
    return f"{token}.{encoded_signature}"


def base64_url_encode(data):
    return base64.b64encode(data).decode('utf-8').replace('=', '').replace('+', '-').replace('/', '_')


def clean_col_name(col: str) -> str:
    return col.strip().replace(" ", "_").replace("(", "").replace(")", "").replace(".", "").replace("/", "_").lower()

def parse_gemini_output(text: str):
    summary = re.search(r"summary_answer:\s*(.*?)(?:filter_condition:|$)", text, re.DOTALL | re.IGNORECASE)
    condition = re.search(r"filter_condition:\s*(.*)", text, re.DOTALL | re.IGNORECASE)

    summary_answer = summary.group(1).strip() if summary else ""
    filter_condition = condition.group(1).strip() if condition else ""

    return summary_answer, filter_condition


def validate_and_apply_filter_condition(df: pl.DataFrame, filter_condition: str):
        try:
            # Rename columns using clean_col_name
            df = df.rename({col: clean_col_name(col) for col in df.columns})

            logger.info(f"Validating and applying filter condition:\n{filter_condition}")

            # AST validation
            tree = ast.parse(filter_condition)
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    if any(alias.name in ["os", "subprocess", "sys"] for alias in node.names):
                        logger.warning("Unsafe import detected in filter condition.")
                        return pl.DataFrame()

            # Evaluate the filter condition string as a Polars expression
            condition_expr = eval(filter_condition, {"__builtins__": None}, {"pl": pl})

            # Ensure the result is a Polars expression
            if not isinstance(condition_expr, pl.Expr):
                logger.warning("Filter condition did not produce a valid Polars expression.")
                return pl.DataFrame()

            # Apply the filter
            filtered_df = df.filter(condition_expr)
            return filtered_df

        except (SyntaxError, ValueError) as e:
            logger.warning(f"Validation error: {e}")
            return pl.DataFrame()
        except Exception as e:
            logger.warning(f"Execution error: {e}")
            return pl.DataFrame()


async def is_omsid_active_instock(payload) -> list:
    try:
        url = ConfigurationManagerUtils.get_service_url("ffa")
        headers = await VantageTokenManager.get_authentication_headers("ffa")
        response_ffa = await AsyncHttpClient.fetch_data(url, payload, headers=headers)
        json_response = response_ffa.json()

        items = json_response['items']
        ids = []

        for item in range(len(items)):
            if items[item]['maxShipToStoreAvailability'] > items[item]['quantity'] or items[item]['maxPickupAvailability'] > items[item]['quantity']:
                ids.append(items[item]['productId'])
        return ids
    except Exception as e:
        logger.error(f"Error checking stock for Payload {payload}: {e}")
        return []

def parse_json_safe(json_str: str) -> Dict[str, Any]:
        try:
            return json.loads(json_str)
        except json.JSONDecodeError as e:
            logger.error(f"JSON decoding error: {e}")
            return {}