import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

import aiohttp
import requests

from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.RecsGraphqlQueries import (
    SEMANTIC_PRODUCT_QUERY,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import (
    ConfigurationManagerUtils,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import (
    RehubConfigOrchestrator,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import (
    AsyncHttpClient,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import (
    AsyncUtilsTasks,
)

logger = logging.getLogger(__name__)


class SearchRetrievalDetails:

    @staticmethod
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
            headers = {"x-experience-name": "application/json"}

            if filter_name in ["asc", "desc"]:
                sort_by = "price"
                sort_order = filter_name
                url = f"https://plp-orchestration-api.hd-srch-prod.gcp.homedepot.com/SearchNav/v2/pages/search?key=magicapronkey&type=json&channel=desktop&keyword={search_term}&navparam=&show=searchreport,metadata,breadcrumbs,skus,templates,dimensions,visualnavs,relatedkeywords,universalsearcharray&storeid={store_id}&pagesize=24&storefilter=all&showSolrQuery=true&sponsored=true&feature=multistore&genericattr=ssku&deliveryzip={store_zip}&customertype=b2c&topattrs=false&sortby={sort_by}&sortorder={sort_order}"
            else:
                sort_by = filter_name
                url = f"https://plp-orchestration-api.hd-srch-prod.gcp.homedepot.com/SearchNav/v2/pages/search?key=magicapronkey&type=json&channel=desktop&keyword={search_term}&navparam=&show=searchreport,metadata,breadcrumbs,skus,templates,dimensions,visualnavs,relatedkeywords,universalsearcharray&storeid={store_id}&pagesize=24&storefilter=all&showSolrQuery=true&sponsored=true&feature=multistore&genericattr=ssku&deliveryzip={store_zip}&customertype=b2c&topattrs=false&sortby={sort_by}"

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

    @staticmethod
    async def retrieve_semantic_search_results(
        question, store_id, store_zip, semantic_product_retrieve
    ):

        details = {}
        headers = {"x-experience-name": "application/json"}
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
            details = await SearchRetrievalDetails.get_product_details(
                question, product_ids, store_id, store_zip
            )
        except Exception:
            logger.exception(
                "Exception in retrieve_semantic_search_results in SearchRetrievalDetails : ",
                exc_info=True,
            )
            details = {}

        return details

    @staticmethod
    async def get_product_details(question, product_ids, store_id, store_zip):
        """
        Retrieve semantic product details from Home Depot's API asynchronously.

        Args:
            question (str): The user's question.
            product_ids (list): A list of product IDs.
            store_id (str): The store ID.
            store_zip (str): The store ZIP code.

        Returns:
            dict: A dictionary containing product details.
        """
        url = ConfigurationManagerUtils.get_service_url(
            service_name="productClientOnlyProduct"
        )
        headers = {"X-Experience-Name": "general-merchandise"}

        async def fetch_product_details(product_id):
            """Fetch product details asynchronously from the API."""
            variables = {
                "itemId": product_id,
                "storeId": str(store_id),
                "zipCode": str(store_zip),
            }
            payload = {"query": SEMANTIC_PRODUCT_QUERY, "variables": variables}

            try:

                response = await AsyncHttpClient.fetch_data(url, payload, headers)

                # ✅ Get content type
                content_type = response.headers.get("Content-Type", "").lower()

                # ✅ If the content type is JSON, parse it normally
                if "application/json" in content_type:
                    data = response.json()

                # ✅ If the content type is text/plain but contains JSON, parse it manually
                elif "text/plain" in content_type:
                    text_data = response.text()
                    try:
                        data = json.loads(text_data)  # ✅ Manually parse text response
                    except json.JSONDecodeError:
                        logger.warning(
                            f"Failed to parse text response as JSON for Product ID {product_id}. Response: {text_data}"
                        )
                        return None
                else:
                    text_data = response.text()
                    logger.warning(
                        f"Unexpected content type '{content_type}' for Product ID {product_id}. Response: {text_data}"
                    )
                    return None  # Ignore unexpected content types

                # ✅ Validate data structure
                product_data = data.get("data", {}).get("product", {})
                if not product_data or not isinstance(product_data, dict):
                    logger.warning(
                        f"Invalid or missing product data for Product ID {product_id}. Response: {data}"
                    )
                    return None

                # ✅ Extract product details safely
                images = product_data.get("media", {}).get("images", [])
                image_url = (
                    images[0]["url"].replace("<SIZE>", "300")
                    if images and isinstance(images[0], dict) and "url" in images[0]
                    else None
                )

                product_name = product_data.get("identifiers", {}).get(
                    "productLabel", ""
                )
                brand_name = product_data.get("identifiers", {}).get("brandName", "")
                price = product_data.get("pricing", {}).get("value", None)

                # ✅ Extract and validate reviews
                reviews = product_data.get("reviews", {})
                if not reviews or not isinstance(reviews, dict):
                    reviews = {}
                average_rating = reviews.get("ratingsReviews", {}).get(
                    "averageRating", ""
                )
                total_reviews = reviews.get("ratingsReviews", {}).get(
                    "totalReviews", ""
                )

                try:
                    average_rating = (
                        float(average_rating)
                        if isinstance(average_rating, (int, float, str))
                        else ""
                    )
                    total_reviews = (
                        int(total_reviews)
                        if isinstance(total_reviews, (int, float, str))
                        else ""
                    )
                except ValueError:
                    logger.warning(
                        f"Invalid rating/review values for Product ID {product_id}."
                    )
                    average_rating, total_reviews = "", ""

                # ✅ Extract category taxonomy
                category = [
                    crumb.get("label", "")
                    for crumb in product_data.get("taxonomy", {}).get("breadCrumbs", [])
                    if crumb.get("dimensionName") == "Category"
                ]

                # ✅ Validate essential fields
                if not product_id or not price:
                    logger.warning(
                        f"Skipping product {product_id} due to missing essential details."
                    )
                    return None

                # ✅ Construct product details response
                product_details = {
                    "itemId": product_id,
                    "brandName": brand_name,
                    "imageUrl": image_url,
                    "price": price,
                    "averageRating": average_rating,
                    "totalReviews": total_reviews,
                    "category": category,
                }
                if question:
                    product_details["description"] = product_name
                    product_details["href"] = (
                        f"https://www.homedepot.com/s/{question.replace(' ', '%20')}"
                    )
                else:
                    product_details["productName"] = product_name
                    product_details["href"] = f"https://homedepot.com/p/{product_id}"

                return product_details

            except aiohttp.ContentTypeError:
                logger.error(
                    f"Failed to decode JSON for Product ID {product_id}. Possible API issue."
                )
            except aiohttp.ClientResponseError as e:
                logger.error(f"HTTP error for Product ID {product_id}: {str(e)}")
            except json.JSONDecodeError:
                logger.error(
                    f"JSON decoding failed for Product ID {product_id}. The response was not valid JSON."
                )
            except Exception as e:
                logger.exception(
                    f"Exception in fetching product details for {product_id}: {str(e)}"
                )

            return None  # Return None in case of any failure

        ### addFeatureSwitch productClientOnlyProduct
        if (
            await RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED
            )
            is False
        ):
            logger.warning("feature switch is disabled for productClientOnlyProduct")
            return []

        # ✅ Create async tasks using AsyncTaskUtils
        tasks = [
            AsyncUtilsTasks.run_async_task(fetch_product_details(product_id))
            for product_id in product_ids
        ]

        # ✅ Execute tasks in parallel using AsyncTaskUtils
        product_details_list = await AsyncUtilsTasks.run_async_tasks(tasks)

        # ✅ Filter out None values and return structured results
        return {
            "product_details": [details for details in product_details_list if details]
        }
