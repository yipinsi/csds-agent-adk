import json
import logging
from typing import Any, Dict, List

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.constants.Constants import INTENT_SEARCH_REC
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import (
    PRODUCT_CLIENT_ONLY_QUERY,
    PRODUCT_INFO_GRAPHQL_QUERY_v2,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import (
    ConfigurationManagerUtils,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import (
    AsyncHttpClient,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import (
    AsyncUtilsTasks,
)

logger = logging.getLogger(__name__)

BATCH_SIZE = 16  # max itemIds per GraphQL call


@staticmethod
async def ground_product_ids_from_markdown(
    markdown_table: str, 
    store_id: str, 
    store_zip: str
) -> Dict[str, Any]:
    """
    ADK-compatible version: Extracts product IDs from markdown table,
    then calls ground_product_ids to fetch full product details.
    
    Args:
        markdown_table: Markdown table string from product search tool
        store_id: Store ID
        store_zip: Store ZIP code
        
    Returns:
        Dict with format: {INTENT_SEARCH_REC: {"plp_search_answer": [...]}}
    """
    try:
        # Extract product IDs from markdown table
        product_ids = _extract_product_ids_from_markdown(markdown_table)
        
        if not product_ids:
            logger.warning("[ground_product_ids_from_markdown] No product IDs found in markdown table")
            return {INTENT_SEARCH_REC: {"plp_search_answer": []}}
        
        logger.info(f"[ground_product_ids_from_markdown] Extracted {len(product_ids)} product IDs: {product_ids[:5]}...")
        
        # Call existing ground_product_ids to fetch full details
        return await ground_product_ids(product_ids, store_id, store_zip)
        
    except Exception as e:
        logger.exception(f"[ground_product_ids_from_markdown] Error: {e}", exc_info=True)
        return {INTENT_SEARCH_REC: {"plp_search_answer": []}}


def _extract_product_ids_from_markdown(markdown_table: str) -> List[str]:
    """
    Extracts product IDs from a markdown table.
    Looks for 'product_id' or 'itemId' column.
    
    Args:
        markdown_table: Markdown table string
        
    Returns:
        List of product ID strings
    """
    try:
        if not markdown_table or not isinstance(markdown_table, str):
            return []
        
        lines = [line.strip() for line in markdown_table.split('\n') if line.strip()]
        
        if len(lines) < 3:  # Need header, separator, data
            return []
        
        # Find header line
        header_line = None
        data_start_idx = 0
        for i, line in enumerate(lines):
            if '|' in line and not line.startswith('|---'):
                header_line = line
                data_start_idx = i + 2  # Skip header and separator
                break
        
        if not header_line:
            return []
        
        # Parse header columns
        columns = [col.strip() for col in header_line.split('|') if col.strip()]
        
        # Find product_id or itemId column index
        product_id_idx = None
        for idx, col in enumerate(columns):
            if col.lower() in ['product_id', 'itemid', 'item_id']:
                product_id_idx = idx
                break
        
        if product_id_idx is None:
            logger.warning(f"[_extract_product_ids_from_markdown] No product_id column found. Columns: {columns}")
            return []
        
        # Extract product IDs from data rows
        product_ids = []
        for line in lines[data_start_idx:]:
            if '|' not in line or line.startswith('|---'):
                continue
            
            values = [val.strip() for val in line.split('|') if val.strip()]
            
            if len(values) > product_id_idx:
                pid = values[product_id_idx].strip()
                if pid and pid not in ['', 'None', 'null']:
                    product_ids.append(pid)
        
        return product_ids
        
    except Exception as e:
        logger.exception(f"[_extract_product_ids_from_markdown] Error: {e}", exc_info=True)
        return []

@staticmethod
async def ground_product_ids(product_ids: List[str], store_id: str, store_zip: str):

    tool_response = {INTENT_SEARCH_REC: {}}
    headers = Constants.SEARCH_GRAPHQL_HEADERS
    url = ConfigurationManagerUtils.get_service_url(service_name="product-information")

    # NEW: keep batch size local (or move to a module constant)
    BATCH_SIZE = Constants.BATCH_SIZE

    def _chunked(seq: List[str], n: int):
        for i in range(0, len(seq), n):
            yield seq[i : i + n]

    def _safe_get_text_json(response) -> Dict[str, Any] | None:
        """Parse JSON whether server replies with JSON or text/plain JSON."""
        content_type = (response.headers.get("Content-Type") or "").lower()
        if "application/json" in content_type:
            return response.json()
        text_data = response.text()
        try:
            return json.loads(text_data)
        except json.JSONDecodeError:
            logger.warning(
                "Failed to parse response as JSON. Snippet: %s", text_data[:500]
            )
            return None

    def _normalize_products(payload_json: dict) -> List[dict]:
        """
        Accepts either:
          data: { product: {...} }                   # single
          data: { product: [...] }                   # list
          data: { products: [...] }                  # list (some schemas)
        Returns a list of product dicts.
        """
        if not payload_json or "data" not in payload_json:
            return []
        data = payload_json.get("data", {})
        products = data.get("products")
        if products is None:
            products = data.get("product")
        if products is None:
            return []
        if isinstance(products, dict):
            return [products]
        if isinstance(products, list):
            return products
        return []

    async def _fetch_batch(batch_ids: List[str]) -> Dict[str, dict]:
        """
        Returns a mapping itemId -> product_response (using extract_product_details),
        **including only products that have a price**.
        """
        try:
            payload = {
                "query": PRODUCT_INFO_GRAPHQL_QUERY_v2,
                "variables": {
                    "skipSubscribeAndSave": False,
                    "skipFavoriteCount": False,
                    "skipPaintDetails": True,
                    "skipSpecificationGroup": False,
                    "skipInstallServices": True,
                    "skipKPF": False,
                    "itemIds": batch_ids,
                    "zipCode": str(store_zip),
                    "storeId": str(store_id),
                },
            }
            response = await AsyncHttpClient.fetch_data(url, payload, headers)
            data = _safe_get_text_json(response)

            logger.info(
                "Product verify batch %s..%s JSON: %s",
                batch_ids[:2],
                batch_ids[-2:],
                str(data)[:1200],
            )

            products = _normalize_products(data)
            out: Dict[str, dict] = {}

            # Build a quick lookup by itemId from response products
            for p in products:
                # Prefer identifiers.itemId, else top-level itemId
                pid = (
                    p.get("itemId")
                    or ((p.get("identifiers") or {}).get("itemId"))
                    or None
                )

                try:
                    # Updated call: pass a product node directly
                    prod_resp = await extract_product_details(p, pid or "")
                except Exception:
                    logger.exception(
                        "extract_product_details failed for %s", pid or "<unknown>"
                    )
                    # NEW: on per-product failure, **skip** (can't guarantee price)
                    continue

                # NEW/IMPORTANT: **only keep if price exists**
                if not prod_resp or prod_resp.get("price") in (None, ""):
                    continue

                if pid:
                    out[pid] = prod_resp

            # NEW: Do NOT create fallback shells for missing ids
            #      (since requirement is to skip products without price)

            return out

        except Exception:
            logger.exception(
                "Exception while fetching batch %s", batch_ids, exc_info=True
            )
            # NEW: on batch failure, return empty so all in this batch are skipped
            return {}

    # Fire batches concurrently
    batch_tasks = [
        AsyncUtilsTasks.run_async_task(_fetch_batch(batch))
        for batch in _chunked(product_ids, BATCH_SIZE)
    ]

    batch_maps: List[Dict[str, dict]] = await AsyncUtilsTasks.run_async_tasks(
        batch_tasks
    )

    # Merge maps and preserve original order for final list
    merged: Dict[str, dict] = {}
    for m in batch_maps:
        merged.update(m)

    # Only include products that actually made it into 'merged' (i.e., have price)
    product_list_verified = [merged[pid] for pid in product_ids if pid in merged]
    tool_response[INTENT_SEARCH_REC]["plp_search_answer"] = product_list_verified
    return tool_response


@staticmethod
async def extract_product_details(product_or_payload, product_id: str):
    """
    Accepts either:
      - A single product node (preferred)
      - OR a full payload with shape {"data": {"product": {...}}}
    Returns a normalized product_response dict.
    """
    # If a full payload was passed, reduce to the product node
    if isinstance(product_or_payload, dict) and "data" in product_or_payload:
        product = (product_or_payload.get("data", {}) or {}).get("product", {}) or {}
    else:
        product = product_or_payload or {}

    # identifiers & core blocks (defensive)
    identifiers = product.get("identifiers") or {}
    pricing = product.get("pricing") or {}
    reviews = product.get("reviews") or {}
    ratings = reviews.get("ratingsReviews") or {}
    media = product.get("media") or {}

    # Prefer actual itemId present on node; fall back to provided product_id
    pid = product.get("itemId") or identifiers.get("itemId") or product_id or ""

    # price handling
    original_price = pricing.get("original", None)
    price = pricing.get("value") or original_price

    # image handling
    images = media.get("images") or []
    image_url = (images[0].get("url") if images else None) or ""
    if isinstance(image_url, str) and "<SIZE>" in image_url:
        image_url = image_url.replace("<SIZE>", "300")

    category = identifiers.get("productType") or ""

    product_response = {
        "searchTerm": "",
        "itemId": pid,
        "description": identifiers.get("productLabel") or None,
        "productName": identifiers.get("productLabel") or None,
        "brandName": identifiers.get("brandName") or "",
        "category": [category] if category else [],
        "href": f"https://www.homedepot.com/p/{pid}" if pid else "",
        "imageUrl": image_url or None,
        "price": price if price not in (None, "") else None,
        "originalPrice": original_price if original_price not in (None, "") else None,
        "averageRating": ratings.get("averageRating") if ratings else None,
        "totalReviews": ratings.get("totalReviews") if ratings else None,
    }

    return product_response
