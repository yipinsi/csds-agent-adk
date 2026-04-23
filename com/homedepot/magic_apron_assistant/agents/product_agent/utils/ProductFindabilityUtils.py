import json
import logging
from collections import OrderedDict, defaultdict
from itertools import chain
from typing import Any, Dict, List

import pandas as pd

from com.homedepot.magic_apron_assistant.constants import Constants, FeatureSwitch
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import (
    PRODUCT_CLIENT_ONLY_QUERY,
    PRODUCT_INFO_GRAPHQL_QUERY,
    PRODUCT_INFO_GRAPHQL_QUERY_v2,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import (
    ConfigurationManagerUtils,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import (
    RehubConfigOrchestrator,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.VantageTokenManager import (
    VantageTokenManager,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import (
    AsyncHttpClient,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import (
    AsyncUtilsTasks,
)

logger = logging.getLogger(__name__)


async def run_searches_in_parallel(search_terms, filter_name, store_id, store_zip):
    """Run multiple search requests asynchronously using AsyncTaskUtils for task management."""

    async def fetch_search_details(search_term):
        """Fetch search details asynchronously."""
        try:
            return {
                search_term: await get_plp_search_details(
                    search_term,
                    filter_name,
                    store_id,
                    store_zip,
                    48,  # Direct async call
                )
            }
        except Exception as e:
            logger.exception(
                f"Search term '{search_term}' failed: %s", e, exc_info=True
            )
            return {search_term: None}

    # ✅ Create tasks using AsyncTaskUtils.run_async_task()
    tasks = [
        fetch_search_details(search_term) for search_term in search_terms
    ]  # No need for `run_async_task`
    search_results = await AsyncUtilsTasks.run_async_tasks(
        tasks
    )  # Handles errors automatically

    # ✅ Merge results into a single list
    merged_unique = list(
        dict.fromkeys(pid for v in search_results[0].values() for pid in v)
    )

    return merged_unique  # ✅ Returns a structured dictionary


async def get_plp_search_details(
    question: str,
    filter_name: str,
    store_id: str,
    store_zip: str,
    semantic_product_retrieve: int = 24,
):
    """
        This is a search tool when customer is looking for or seeking for the product.

    Args:
    item_id (str): The OMS ID of the product.
    store_id (str): The store ID associated with the product.
    zip_code (str): The ZIP code associated with the store.
    user_question (str): The user_question asked by the user.
    filter_name (str): The filter name associated with the product.

        Returns:
        dict: Search results for the product.
    """
    plp_orc_result, plp_orc_type = await retrieve_search_results(
        question, filter_name, store_id, store_zip
    )
    if plp_orc_type == "skus":
        plp_orc_result = search_output(plp_orc_result)
    if plp_orc_type == "redirect":
        plp_orc_result = await retrieve_semantic_search_results(
            question, store_id, store_zip, semantic_product_retrieve
        )
    return plp_orc_result


def search_output(skus_data):
    """
    Processes SKU final_output to generate a search output with product details.

    Args:
        skus_data (list): A list of SKU dictionaries.

    Returns:
        dict: A dictionary containing the search output with product details.
    """
    try:
        # fastest general way (C-optimized list comprehension)
        product_ids = [p["productId"] for p in skus_data if "productId" in p]

        # (optional) unique, order-preserving
        product_ids_unique = list(dict.fromkeys(product_ids))

        # Construct the final result dictionary

        return product_ids_unique

    except Exception as e:
        logger.exception("Error in search_output %s", e, exc_info=True)
        return {}


async def retrieve_search_results(
    search_term: str, filter_name: str, store_id: str, store_zip: str
):
    try:
        ### addFeatureSwitch plpOrchestrationAPI
        if (
            await RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.PLP_ORCHESTRATION_API_ENABLED
            )
            is False
        ):
            logger.warning("feature switch is disabled for plpOrchestrationAPI")
            return None, "redirect"
        url = None
        data = None

        headers = Constants.JSON_HEADERS

        if filter_name in ["asc", "desc"]:
            sort_by = "price"
            sort_order = filter_name
            url = (
                f"https://plp-orchestration-api.hd-srch-prod.gcp.homedepot.com/SearchNav/v2/pages/search?"
                f"key=magicapronkey&type=json&channel=desktop&keyword={search_term}&navparam=&show=searchreport,"
                f"metadata,breadcrumbs,skus,templates,dimensions,visualnavs,relatedkeywords,universalsearcharray"
                f"&storeid={store_id}&pagesize=24&storefilter=all&showSolrQuery=true&sponsored=true"
                f"&feature=multistore&genericattr=ssku&deliveryzip={store_zip}&customertype=b2c&topattrs=false"
                f"&sortby={sort_by}&sortorder={sort_order}"
            )
        else:
            sort_by = filter_name
            url = (
                f"https://plp-orchestration-api.hd-srch-prod.gcp.homedepot.com/SearchNav/v2/pages/search"
                f"?key=magicapronkey&type=json&channel=desktop&keyword={search_term}&navparam=&show=searchreport,"
                f"metadata,breadcrumbs,skus,templates,dimensions,visualnavs,relatedkeywords,universalsearcharray"
                f"&storeid={store_id}&pagesize=24&storefilter=all&showSolrQuery=true&sponsored=true&feature=multistore"
                f"&genericattr=ssku&deliveryzip={store_zip}&customertype=b2c&topattrs=false&sortby={sort_by}"
            )

        logger.info(f"PLP ORCH API :::: {url}")
        # Sending a GET request to the API
        response = await AsyncHttpClient.send_get_request(url, headers=headers)
        # Extracting the JSON response
        data = response.json()
        skus = data.get("skus") if data else None
        if skus:
            skus_data = data["skus"]
            return skus_data, "skus"
        else:
            return None, "redirect"
    except Exception:
        logger.exception(
            "Exception in retrieve_search_results in SearchRetrievalDetails : ",
            exc_info=True,
        )
        return None, "redirect"


async def retrieve_semantic_search_results(
    question, store_id, store_zip, semantic_product_retrieve
):
    product_ids = []
    headers = Constants.JSON_HEADERS
    url = "https://api.edge-pr.homedepot.com/modelorchestrationservice/v1/retrieve"
    product_info_var = {
        "channel": "DESKTOP",
        "userKeyword": str(question),
        "debug": True,
        "model": "semantic",
        "storeFilter": "all",
        "location": {"storeId": str(store_id)},
    }

    try:
        ### addFeatureSwitch modelOrchAPI
        if (
            await RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.MODEL_ORCHESTRATION_API_ENABLED
            )
            is False
        ):
            logger.warning("feature switch is disabled for modelOrchAPI")
            return {}

        # make the http GET request to Countdown API
        api_result = await AsyncHttpClient.fetch_data(
            url=url, payload=product_info_var, headers=headers
        )

        response = api_result.json()
        logger.info(
            f"Model Orch API :::: {url} | Query: {response.get('userKeyword')} | Status: {api_result.status_code}"
        )
        product_ids = [
            data["itemId"] for data in response["items"][:semantic_product_retrieve]
        ]
    except Exception:
        logger.exception(
            "Exception in retrieve_semantic_search_results in SearchRetrievalDetails : ",
            exc_info=True,
        )
        product_ids = []

    return product_ids


@staticmethod
async def product_information_pd(
    product_ids: List[str], store_id: str, store_zip: str, df_only=False
) -> str:
    """
    Get product information for a list of product IDs, batching up to 16 per GraphQL call.
    Args:
        product_ids: List of product IDs to get information for
        store_id: The store ID to filter products by
        store_zip: The delivery zip code to filter products by
    Returns:
        A markdown string containing a dataframe view of product information, or None.
    """
    headers = {
        "x-experience-name": "graphqlApi",
        "Content-Type": "application/json",
    }
    url = "https://www.edge-pr.homedepot.com/federation-gateway/graphql"
    BATCH_SIZE = 16  # GraphQL allows up to 16 itemIds per request

    def _chunked(seq: List[str], n: int):
        for i in range(0, len(seq), n):
            yield seq[i : i + n]

    def _safe_get_text_json(response):
        """Return parsed JSON whether the server replies with JSON or text/plain JSON."""
        content_type = response.headers.get("Content-Type", "").lower()
        if "application/json" in content_type:
            return response.json()
        text_data = response.text()
        try:
            return json.loads(text_data)
        except json.JSONDecodeError:
            logger.warning(
                "Failed to parse response as JSON. Response: %s", text_data[:500]
            )
            return None

    def _normalize_products(payload_json: dict):
        """
        Accepts either:
          data: { product: {...} }                   # single
        or
          data: { product: [...]} or { products: [...] }   # multiple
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
            # single object
            return [products]
        if isinstance(products, list):
            return products
        # Unexpected shape
        return []

    def _extract_product_row(product_data: dict) -> dict | None:
        try:
            if not product_data:
                return None

            result = {}
            # identifiers
            identifiers = product_data.get("identifiers", {}) or {}
            pricing = product_data.get("pricing", {}) or {}
            reviews = product_data.get("reviews", {}) or {}
            ratings = reviews.get("ratingsReviews", {}) or {}

            result["product_id"] = product_data.get("itemId", "") or identifiers.get(
                "itemId", ""
            )
            result["storeSkuNumber"] = identifiers.get("storeSkuNumber", "")
            # current & original price
            current_price = pricing.get("value")
            result["currentPrice"] = current_price

            original_price = pricing.get("original")
            result["originalPrice"] = (
                original_price
                if original_price not in (None, "")
                else result["currentPrice"]
            )

            # skip this row if no price info, as the downstream product grounding process will filter it out and cause empty product cards
            if current_price in (None, "") and original_price in (None, ""):
                return None

            result["brandName"] = identifiers.get("brandName", "")
            result["productName"] = identifiers.get("productLabel", "")

            # reviews
            if ratings:
                result["totalReviews"] = ratings.get("totalReviews", 0)
                result["averageRating"] = ratings.get("averageRating", 0)

            # favorites (keep your existing key name to avoid downstream breakage)
            fav_detail = product_data.get("favoriteDetail") or {}
            result["numberOfFavorates"] = fav_detail.get("count", 0)

            # key product features (defensive)
            kpf = (product_data.get("keyProductFeatures") or {}).get(
                "keyProductFeaturesItems"
            ) or []
            for item in kpf:
                for feat in item.get("features", []) or []:
                    name = feat.get("name")
                    val = feat.get("value")
                    if name:
                        result[name] = val

            # specification group: only "Details"
            for group in product_data.get("specificationGroup") or []:
                if group.get("specTitle") != "Details":
                    continue
                for spec in group.get("specifications") or []:
                    spec_name = spec.get("specName")
                    spec_val = spec.get("specValue")
                    if spec_name:
                        result[spec_name] = spec_val

            return result
        except Exception:
            logger.exception("Error extracting product row", exc_info=True)
            return None

    async def fetch_batch(batch_item_ids: List[str]) -> list[dict]:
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
                    "itemIds": batch_item_ids,
                    "zipCode": str(store_zip),
                    "storeId": str(store_id),
                },
            }
            response = await AsyncHttpClient.fetch_data(url, payload, headers)
            data = _safe_get_text_json(response)
            logger.info(
                f"Response JSON for Product IDs {batch_item_ids}: {str(data)[:1000]}"
            )
            products_list = _normalize_products(data)
            rows = []
            for p in products_list:
                row = _extract_product_row(p)
                if row:
                    rows.append(row)
            # If API returns nothing (e.g., unknown IDs), fill minimal rows for traceability
            if not rows:
                for pid in batch_item_ids:
                    rows.append(
                        {
                            "product_id": pid,
                            "storeSkuNumber": "",
                            "currentPrice": None,
                            "originalPrice": None,
                        }
                    )
            return rows
        except Exception:
            logger.exception(
                f"Exception in fetch_batch for products {batch_item_ids}", exc_info=True
            )
            # return minimal rows for traceability
            return [
                {
                    "product_id": pid,
                    "storeSkuNumber": "",
                    "currentPrice": None,
                    "originalPrice": None,
                }
                for pid in batch_item_ids
            ]

    try:
        # Fire batches of up to 16 itemIds each
        batch_tasks = [
            AsyncUtilsTasks.run_async_task(fetch_batch(batch))
            for batch in _chunked(product_ids, BATCH_SIZE)
        ]
        batch_results: list[list[dict]] = await AsyncUtilsTasks.run_async_tasks(
            batch_tasks
        )

        # Flatten and filter None
        non_error_product_info = [
            row for batch in batch_results for row in (batch or []) if row is not None
        ]

        if not non_error_product_info:
            logger.warning("No product information found.")
            return []

        product_info_df = pd.DataFrame(non_error_product_info)
        if df_only:
            return product_info_df

        # Drop columns with >=90% missing
        product_info_df = product_info_df.dropna(
            thresh=max(1, int(len(product_info_df) * 0.1)), axis=1
        )

        # get the in-store location for the products
        product_info_df["storeSkuNumber"] = product_info_df.get(
            "storeSkuNumber", pd.Series("", index=product_info_df.index)
        )
        sku_list = product_info_df["storeSkuNumber"].fillna("").tolist()
        product_info_df["in_store_location"] = await get_product_instore_location(
            sku_list, store_id
        )

        # remove the storeSkuNumber column
        if "storeSkuNumber" in product_info_df.columns:
            product_info_df.drop(columns=["storeSkuNumber"], inplace=True)

        logger.info(
            "the head of the product_info_df is: %s",
            product_info_df.iloc[:2].to_dict(orient="records"),
        )
        logger.info("the shape of the product_info_df is: %s", product_info_df.shape)

        product_info_markdown = [
            "--- START OF Search Catalog Data ---",
            product_info_df.to_markdown(index=False, tablefmt="github"),
            "--- END OF Search Catalog Data ---",
        ]
        product_info_str = "\n".join(product_info_markdown)
        return product_info_str

    except Exception:
        logger.exception("Exception in processing get_product_info", exc_info=True)
        return None


try:
    import orjson as _json

    _json_loads = _json.loads
except Exception:
    import json as _json

    _json_loads = _json.loads

logger = logging.getLogger(__name__)

MISSING_SENTINELS = {None, ""}


def _is_missing(v: Any) -> bool:
    return v in MISSING_SENTINELS


def _escape_md(v: Any) -> str:
    if v is None:
        return ""
    s = str(v)
    # only touch strings that actually need escaping
    return s.replace("|", r"\|") if "|" in s else s


def _markdown_table(
    rows: List[Dict[str, Any]], cols: List[str], max_rows: int = 48
) -> str:
    if not rows or not cols:
        return ""
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    body = [
        "| " + " | ".join(_escape_md(r.get(c, "")) for c in cols) + " |"
        for r in rows[:max_rows]
    ]
    return " ".join((header, sep, *body))


def _unique_in_order(seq: List[str]) -> List[str]:
    # Ordered de-dup (preserve first occurrence)
    return list(OrderedDict.fromkeys(seq).keys())


async def product_information_v4(
    product_ids: List[str], store_id: str, store_zip: str
) -> str | None:
    """
    Faster version: dedup ids & skus, single-pass stats, slim projection.
    """
    headers = Constants.SEARCH_GRAPHQL_HEADERS
    url = ConfigurationManagerUtils.get_service_url(service_name="product-information")

    # ——— micro helpers ———
    def _chunked(seq: List[str], n: int):
        for i in range(0, len(seq), n):
            yield seq[i : i + n]

    def _safe_get_text_json(response):
        ct = (response.headers.get("Content-Type") or "").lower()
        if "application/json" in ct:
            return response.json()
        text_data = response.text()
        try:
            return _json_loads(text_data)
        except Exception:
            if logger.isEnabledFor(logging.DEBUG):
                logger.debug("JSON parse failed; snippet: %s", text_data[:400])
            return None

    def _normalize_products(payload_json: dict) -> List[dict]:
        if not payload_json:
            return []
        data = payload_json.get("data") or {}
        products = data.get("products") or data.get("product")
        if products is None:
            return []
        return (
            products
            if isinstance(products, list)
            else [products] if isinstance(products, dict) else []
        )

    def _extract_row(p: dict) -> dict | None:
        try:
            identifiers = p.get("identifiers") or {}
            pricing = p.get("pricing") or {}
            ratings = (p.get("reviews") or {}).get("ratingsReviews") or {}
            fav = p.get("favoriteDetail") or {}

            cur = pricing.get("value")
            orig = pricing.get("original")
            curv = cur if cur not in (None, "") else "add to cart to see price"
            origv = orig if orig not in (None, "") else curv

            base = {
                "product_id": p.get("itemId") or identifiers.get("itemId", ""),
                "storeSkuNumber": identifiers.get("storeSkuNumber", "") or "",
                "currentPrice": curv,
                "originalPrice": origv,
                "brandName": identifiers.get("brandName", ""),
                "productName": identifiers.get("productLabel", ""),
                "totalReviews": ratings.get("totalReviews", 0),
                "averageRating": ratings.get("averageRating", 0),
                "numberOfFavorates": fav.get("count", 0),
            }

            # KPF flatten
            kpf_items = (p.get("keyProductFeatures") or {}).get(
                "keyProductFeaturesItems"
            ) or []
            for item in kpf_items:
                for feat in item.get("features") or []:
                    n, v = feat.get("name"), feat.get("value")
                    if n:
                        base[n] = v

            # Only "Details"
            for g in p.get("specificationGroup") or []:
                if g.get("specTitle") == "Details":
                    for s in g.get("specifications") or []:
                        n, v = s.get("specName"), s.get("specValue")
                        if n:
                            base[n] = v

            return base
        except Exception:
            logger.exception("extract_row failed", exc_info=True)
            return None

    async def fetch_batch(batch: List[str]) -> List[dict]:
        payload = {
            "query": PRODUCT_INFO_GRAPHQL_QUERY_v2,
            "variables": {
                "skipSubscribeAndSave": False,
                "skipFavoriteCount": False,
                "skipPaintDetails": True,
                "skipSpecificationGroup": False,
                "skipInstallServices": True,
                "skipKPF": False,
                "itemIds": batch,
                "zipCode": str(store_zip),
                "storeId": str(store_id),
            },
        }
        try:
            resp = await AsyncHttpClient.fetch_data(url, payload, headers)
            data = _safe_get_text_json(resp)
            if logger.isEnabledFor(logging.DEBUG):
                logger.debug("products got for %d ids", len(batch))
            prods = _normalize_products(data)
            rows = [r for r in (_extract_row(p) for p in prods) if r]
            return (
                rows
                if rows
                else [
                    {
                        "product_id": pid,
                        "storeSkuNumber": "",
                        "currentPrice": None,
                        "originalPrice": None,
                    }
                    for pid in batch
                ]
            )
        except Exception:
            logger.exception("fetch_batch exception", exc_info=True)
            return [
                {
                    "product_id": pid,
                    "storeSkuNumber": "",
                    "currentPrice": None,
                    "originalPrice": None,
                }
                for pid in batch
            ]

    try:
        # 0) Dedup itemIds to reduce total calls & payload
        dedup_item_ids = _unique_in_order([str(x) for x in product_ids if x])
        if not dedup_item_ids:
            return None

        # 1) parallel fetch with max server batch size
        batches = list(_chunked(dedup_item_ids, Constants.BATCH_SIZE))
        tasks = [AsyncUtilsTasks.run_async_task(fetch_batch(b)) for b in batches]
        results: List[List[dict]] = await AsyncUtilsTasks.run_async_tasks(tasks)
        rows_all = [r for r in chain.from_iterable(results) if r]

        if not rows_all:
            logger.warning("No product info.")
            return None

        # 2) Single pass: normalize, count non-missing per column
        non_missing_counts = defaultdict(int)
        norm_rows = []
        for r in rows_all:
            # normalize SSKU as str and not None/False
            ssku = r.get("storeSkuNumber")
            ssku = "" if ssku in (None, False) else str(ssku)
            r["storeSkuNumber"] = ssku
            norm_rows.append(r)
            for k, v in r.items():
                if not _is_missing(v):
                    non_missing_counts[k] += 1

        total = len(norm_rows)
        min_non_missing = max(1, int(total * 0.10))
        keep_cols = [
            k for k, cnt in non_missing_counts.items() if cnt >= min_non_missing
        ]

        # 3) Dedup SKUs for location call (often big win)
        sku_order = [r.get("storeSkuNumber", "") for r in norm_rows]
        unique_skus = _unique_in_order([s for s in sku_order if s])
        locations_map: Dict[str, Any] = {}
        if unique_skus:
            locs = await get_product_instore_location(unique_skus, store_id) or []
            # map unique_skus -> locs safely
            for s, loc in zip(unique_skus, locs):
                locations_map[s] = "" if loc is None else loc

        # attach locations without zip_longest / index juggling
        for r in norm_rows:
            s = r.get("storeSkuNumber", "")
            r["in_store_location"] = locations_map.get(s, "")

        # ensure in_store_location is kept & hide storeSkuNumber from output
        if "storeSkuNumber" in keep_cols:
            keep_cols.remove("storeSkuNumber")
        if "in_store_location" not in keep_cols:
            keep_cols.append("in_store_location")

        # 4) Column order: prefer first row’s order, then rest
        first_keys = list(norm_rows[0].keys())
        ordered = [k for k in first_keys if k in keep_cols]
        ordered += [k for k in keep_cols if k not in set(ordered)]
        cols = ordered[:20]

        table_md = _markdown_table(norm_rows, cols, max_rows=48)

        logger.info("product_info fast: rows=%d cols=%d", len(norm_rows), len(cols))
        return table_md

    except Exception:
        logger.exception("product_information_v3 top-level exception", exc_info=True)
        return None


#TODO merge with get_aisle_bay_info or delete if unused flow
@staticmethod
async def get_product_instore_location(sku_ids: List[str], store_id: str) -> List[str]:
    """
    Get the in-store location of products by their SKU id.
    Args:
        sku_ids: List of SKU ids to get in-store location for
        store_id: The store ID to filter products by
    Returns:
        A List of strings (or None if not found) containing aisle and bay information for each SKU id.
    """
    valid_sku_ids = [sku_id for sku_id in sku_ids if sku_id]
    logger.info(f"Fetching in-store location for SKUs: {valid_sku_ids} in store {store_id}")
    base_url = ConfigurationManagerUtils.get_service_url(service_name="aisle-bay")
    url = f"{base_url}/{store_id}/aisle/bay/sku"
    headers = await VantageTokenManager.get_authentication_headers("aisle-bay")
    params = {"skuId": ",".join(valid_sku_ids)}
    records = {}
    try:
        response = await AsyncHttpClient.send_get_request(url=url, headers=headers, params=params)
        if response.status_code == 200:
            data = response.json()
            for item in data.get("storeSkus", []):
                storeSkuId = item.get("storeSkuId")
                location = item.get("aisleBayInfo", {}).get("invLocDesc", "")
                if storeSkuId:
                    records[storeSkuId] = location
        else:
            logger.error(
                f"Failed to get in-store location for SKUs {valid_sku_ids} in store {store_id}. Status code: {response.status_code}"
            )
    except Exception as e:
        logger.error(f"Error fetching aisle bay info: {str(e)}", exc_info=True)

    # return a list of strings, if the storeSkuId is not in the records, return 'only available online'
    in_store_locations = []
    for sku_id in sku_ids:
        if sku_id in records:
            in_store_locations.append(records[sku_id])
        else:
            in_store_locations.append("only available online")
    return in_store_locations

@staticmethod
def prepare_output(plp_search_result, search_query):
    final_output = {"summary_desc": "", "products": []}

    plp_search_term = plp_search_result.get(search_query)
    product_details = plp_search_result.get(search_query, {}).get("product_details", [])
    if not product_details:
        return final_output  # Skip if no product details are available

    for top_product in product_details:

        product = {
            "searchTerm": search_query,
            "itemId": top_product.get("itemId", ""),
            "description": top_product.get("description", ""),
            "productLabel": top_product.get("description", ""),
            "brandName": top_product.get("brandName", ""),
            "category": top_product.get("category", ""),
            "href": top_product.get("href", ""),
            "imageUrl": top_product.get("imageUrl", ""),
            "price": top_product.get("price", ""),
            "averageRating": top_product.get("averageRating", ""),
            "totalReviews": top_product.get("totalReviews", ""),
        }
        final_output["products"].append(product)
    return final_output
