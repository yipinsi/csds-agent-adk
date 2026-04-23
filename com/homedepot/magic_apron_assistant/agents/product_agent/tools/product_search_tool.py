import ast
import json
import logging
import re
from typing import Annotated, Any, Dict, List, Optional, Tuple
import time

import pandas as pd
import polars as pl
from google.adk.tools import ToolContext, FunctionTool
import numpy as np
from google.cloud import aiplatform
from google.cloud import aiplatform_v1

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.constants.Constants import INTENT_SEARCH_REC
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import (
    PRODUCT_CLIENT_ONLY_QUERY,
    PRODUCT_INFO_GRAPHQL_QUERY,
)
from com.homedepot.magic_apron_assistant.processors.SearchProcessor import (
    SearchProcessor,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.utils import (
    ProductFindabilityUtils,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import (
    AsyncHttpClient,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import (
    AsyncUtilsTasks,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import (
    RehubConfigOrchestrator,
)
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.agents.product_agent.utils.VectorSearchUtils import (
    VectorSearchConfig,
    VectorSearchClientManager,
    setup_vector_search_async_client,
)

logger = logging.getLogger(__name__)


async def get_product_search(
    tool_context: ToolContext, store_id: str, store_zip: str, search_term: str
) -> str:
    """
    Search the Home Depot product catalog for products matching a search query.

    This tool searches the catalog and returns a **markdown table** (as a string). The table includes item_id, pricing, brand, name, ratings, reviews, favorites, and key attributes.

    **When to Use This Tool:**
    - Customer asks to search for products (e.g., "find me some drills", "search for refrigerators")
    - Customer wants to browse a product category
    - Customer needs to compare multiple products
    - You need an item_id to call another tool (e.g., fulfillment, product details) but don't have one — search by product name first, then use the product_id from results

    **Search Term Instructions:**
    - Use concise, direct keywords: "cordless drill", "ceiling fan", "kitchen faucet"
    - Include brand if specified: "DeWalt drill", "GE refrigerator"
    - Avoid verbose phrases: Use "deck framing hammer" instead of "hammer for building a deck"
    - You **MUST** generate search terms in ENGLISH only.

    Args:
        store_id (str): The store identifier
        store_zip (str): The delivery zip code
        search_term (str): The keyword or phrase to search for in the product catalog

    Returns:
        str: A markdown-formatted table string containing products with their attributes

    Example Usage:
        >>> get_product_search(store_id="123", store_zip="90210", search_term="cordless drill")
        >>> get_product_search(store_id="123", store_zip="90210", search_term="stainless steel refrigerator")
    """

    try:
        logger.info(
            f"[get_product_search] Searching for: {search_term}, Store: {store_id}, Zip: {store_zip}"
        )

        tool_context.state["intent"].append(Constants.INTENT_SEARCH)

        search_worker = ProductSearch(
            search_term=search_term,
            store_id=store_id,
            delivery_zip=store_zip,
            llm_generated_code=None,
            use_plp_orchestration=False,
        )

        search_results = await search_worker.search()
        tool_context.state["search_results"] = search_results

        return search_results

    except Exception as e:
        error_msg = f"Error: Failed to get product search results."
        logger.error(
            f"Error in Product Agent Tool: get_product_search. Error: {str(e)}",
            exc_info=True,
        )
        return error_msg


async def get_product_search_with_filter(
    tool_context: ToolContext,
    store_id: str,
    store_zip: str,
    search_term: str,
    filter_code: str,
) -> str:
    """
    Search for products and apply a Polars DataFrame filter/sort expression.

    Retrieves up to 96 products, applies the filter_code, returns up to 24 results as a markdown table.
    The filter expression operates on a Polars DataFrame named `df` and should return a filtered/sorted DataFrame.

    **When to Use:**
    - Customer wants products filtered by price, rating, brand, or attributes
    - Customer wants sorted results (cheapest, highest rated, most reviewed)
    - Need to narrow search results with specific criteria

    **Search Term Best Practices:**
    - Use concise, direct keywords: "cordless drill", "ceiling fan", "kitchen faucet"
    - Include brand if specified: "DeWalt drill", "GE refrigerator"
    - Avoid verbose phrases: Use "deck framing hammer" instead of "hammer for building a deck"
    - Focus on product type, not usage context

    **Filter Code Syntax (Polars):**
    - Reference DataFrame: `df`
    - Reference columns: `pl.col('column_name')`
    - Price filter: `df.filter(pl.col('currentPrice') < 100)`
    - Brand filter: `df.filter(pl.col('brandName') == 'DeWalt')`
    - Sort by price: `df.sort('currentPrice', descending=False)`
    - Combined: `df.filter(pl.col('averageRating') >= 4.0).sort('currentPrice').head(10)`

    **Available Columns:**
    product_id, currentPrice, originalPrice, brandName, productName, totalReviews, averageRating, numberOfFavorites
    (plus product-specific attributes like dimensions, colors, materials)

    **Error Handling:**
    If filter fails, returns error message + 24 unfiltered results. Do NOT apologize for errors.
    Alternative: Use `get_product_search` with more specific search terms instead of complex filters.

    Args:
        store_id: Store identifier
        store_zip: Delivery zip code
        search_term: Product keyword/phrase (concise, e.g., "drill", "ceiling fan")
        filter_code: One-line Polars expression (e.g., "df.filter(pl.col('currentPrice') < 100)")

    Returns:
        str: Markdown table with up to 24 filtered products, or error + unfiltered results

    Example:
        >>> apply_product_filter(store_id="123", store_zip="90210", search_term="cordless drill", filter_code="df.filter(pl.col('currentPrice') < 100)")
        >>> apply_product_filter(store_id="123", store_zip="90210", search_term="stainless steel refrigerator", filter_code="df.sort('averageRating', descending=True)")
    """

    try:
        logger.info(
            f"[apply_product_filter] Searching for: {search_term}, Filter: {filter_code}, "
            f"Store: {store_id}, Zip: {store_zip}"
        )

        tool_context.state["intent"].append(Constants.INTENT_SEARCH)

        filter_worker = ProductSearch(
            search_term=search_term,
            store_id=store_id,
            delivery_zip=store_zip,
            llm_generated_code=filter_code,
        )

        search_results = await filter_worker.search()
        tool_context.state["search_results"] = search_results

        return search_results

    except Exception as e:
        error_msg = f"Error: Failed to get product search with filter results."
        logger.error(
            f"Error in Product Agent Tool: get_product_search_with_filter. Error: {str(e)}",
            exc_info=True,
        )
        return error_msg


class ProductSearch:
    """
    Internal class that handles product search operations including:
    - Calling Home Depot's PLP (Product Listing Page) orchestration API
    - Extracting product attributes
    - Applying filters and sorts
    - Formatting results as markdown tables
    """

    def __init__(
        self,
        search_term: str,
        store_id: str,
        delivery_zip: str,
        llm_generated_code: str | None,
        use_plp_orchestration=True,
    ):
        self.search_term = search_term
        self.llm_generated_code = llm_generated_code
        self.store_id = store_id
        self.delivery_zip = delivery_zip
        self.use_plp_orchestration = use_plp_orchestration

    @staticmethod
    def _get_numeric_conversion_ratio(series: pd.Series) -> tuple[float, pd.Series]:
        """
        Analyzes a pandas Series to determine how many values can be converted to numeric.
        Returns the conversion ratio and the numeric series.
        """
        first_parts = series.astype(str).str.split().str[0]
        numeric_values = pd.to_numeric(first_parts, errors="coerce")
        valid_count = numeric_values.notna().sum()
        return valid_count / series.notna().sum(), numeric_values

    def _product_information_table_cleanup(
        self, product_info_df: pd.DataFrame
    ) -> pd.DataFrame:
        """
        Cleans up the product information DataFrame by:
        - Removing columns with too many NaN values
        - Limiting to 40 columns max
        - Converting columns to numeric where appropriate (>90% conversion rate)
        """
        # Remove columns where first 10 rows have at least 8 NaN values, cap at 40 columns
        product_info_df_columns = (
            product_info_df.iloc[:10].dropna(thresh=2, axis=1).columns[:40]
        )

        product_info_df = product_info_df[product_info_df_columns]
        if "storeSkuNumber" in product_info_df.columns:
            product_info_df = product_info_df.drop("storeSkuNumber", axis=1)

        # Threshold for conversion
        threshold = 0.9

        for col in product_info_df.columns:
            if col in ["product_id", "productName"]:
                continue
            ratio, numeric_series = self._get_numeric_conversion_ratio(
                product_info_df[col]
            )
            if ratio > threshold:
                product_info_df[col] = numeric_series

        return product_info_df

    @staticmethod
    def _product_information_table_summary_markdown(
        df: pd.DataFrame,
        head_of_table: int,
        table_schema: bool,
        table_shape: bool,
    ) -> str:
        """
        Generate a Markdown summary of a pandas DataFrame including schema and head.
        """
        re = ""
        if table_shape:
            re += "# DataFrame Summary\n"
            re += f"- **Number of rows**: {len(df)}\n"
            re += f"- **Number of columns**: {len(df.columns)}\n"
        if table_schema:
            re += "\n## Column Statistics\n"
            for col in df.columns:
                dtype = df[col].dtype
                re += f"### Column: `{col}`\n"
                re += f"- **Data type**: {dtype}\n"
                if col == "product_id":
                    continue

                if dtype == "object" or dtype == "string":
                    unique_values = df[col].dropna().unique()
                    re += f"- **Total unique values**: {len(unique_values)}\n"
                    if len(unique_values) < 0.7 * len(df):
                        top_10 = df[col].value_counts().head(10)
                        re += "- **Top 10 unique values**:\n"
                        re += "  ```\n"
                        re += "\n".join(
                            [f"{val}: {count}" for val, count in top_10.items()]
                        )
                        re += "  ```\n"
                elif pd.api.types.is_numeric_dtype(df[col]):
                    min_val = df[col].min()
                    max_val = df[col].max()
                    re += f"- **Range**: {min_val} to {max_val}\n"
                else:
                    re += "- **No specific statistics available for this data type.**\n"
        re += "\n## Head of Table\n"
        re += "```\n"
        re += df.head(head_of_table).to_markdown(index=False)
        re += "```\n"
        return re

    @staticmethod
    def l2_normalize(vector) -> np.ndarray:
        """
        L2 normalize a vector.

        Args:
            vector: Input vector to normalize

        Returns:
            L2 normalized vector
        """
        vector = np.array(vector, dtype=np.float32)
        norm = np.linalg.norm(vector)
        if norm == 0:
            return vector
        return vector / norm

    async def _get_query_embedding(
        self, user_query: str, config: VectorSearchConfig
    ) -> np.ndarray:
        """Generate embedding for user query using the SBERT model endpoint."""

        logger.info(
            f"Generating embedding for query: '{user_query}' using endpoint: {config.EMBEDDING_ENDPOINT_NAME}"
        )
        embedding_endpoint = aiplatform.Endpoint(
            endpoint_name=config.EMBEDDING_ENDPOINT_NAME
        )
        response = await embedding_endpoint.predict_async(
            instances=[{"data": user_query}]
        )

        normalized = ProductSearch.l2_normalize(response.predictions[0])
        logger.info(
            f"Query embedding for '{user_query}': dim={len(normalized)}, first_10={normalized[:10].tolist()}, norm={float(np.linalg.norm(normalized)):.6f}"
        )
        return normalized

    async def _get_top_k_similar_attributes(
        self,
        user_query: str,
        available_attributes: List[str],
        top_k: int = 10,
        score_threshold: float = 0.1,
        config: Optional[VectorSearchConfig] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve top K similar attributes to a user query using Vertex AI vector search with dynamic filtering.

        This is an ASYNC method to prevent blocking the event loop during:
        - Embedding generation (SBERT model inference)
        - gRPC vector search calls

        This method implements a Self-Referential Token Strategy for dynamic filtering:
        - The search space is restricted to ONLY the attributes present in the current DataFrame
        - Restricts are applied to the IndexDatapoint (hardware-level filtering at the index)

        Architecture:
            Each attribute in the index is configured with metadata:
            {
              "id": "Battery Voltage (V)",
              "embedding": [...],
              "restricts": [{"namespace": "attribute_name", "allow": ["Battery Voltage (V)"]}]
            }

            At query time, only attributes in available_attributes are searched, reducing
            the search space from ~5,000 catalog attributes to a smaller set of attributes in this product set.

        Args:
            user_query (str): Search query (e.g., "cordless drill", "Ryobi drill")
            available_attributes (List[str]): Attributes present in current DataFrame (dynamic subset)
            top_k (int): Number of most similar attributes to return
            score_threshold (float): Minimum similarity score to consider (0.0-1.0)
            config (Optional[VectorSearchConfig]): Configuration override

        Returns:
            List[Dict[str, Any]]: Top-K matching attributes with rank and similarity score.
                                  Empty list if no matches found or on error.

        Example:
            >>> available_attrs = ['Battery Voltage (V)', 'Chuck Size (In.)', 'Motor Type', ...]
            >>> top_attrs = await self._get_top_k_similar_attributes(
            ...     user_query="Ryobi drill",
            ...     available_attributes=available_attrs,
            ...     top_k=10
            ... )
            >>> # Returns: [{'rank': 1, 'attribute_name': 'Motor Type', 'similarity_score': 0.52}, ...]
        """
        if config is None:
            config = VectorSearchClientManager.config or VectorSearchConfig()

        try:
            # Step 1: Generate query embedding asynchronously (prevents blocking)
            start_embedding_time = time.time()
            query_embedding = await self._get_query_embedding(user_query, config)
            end_embedding_time = time.time()
            logger.info(
                f"Generated query embedding in {end_embedding_time - start_embedding_time:.2f} seconds."
            )

            # Step 2: Use cached async vector search client when available
            vector_search_client = (
                VectorSearchClientManager.client
                or await setup_vector_search_async_client(config)
            )

            # Step 3: Build search request with dynamic restricts based on available attributes
            neigh_count = (
                int(config.NEIGHBOR_COUNT)
                if config.NEIGHBOR_COUNT is not None
                else top_k
            )
            min_score_threshold = (
                float(config.SCORE_THRESHOLD)
                if config.SCORE_THRESHOLD is not None
                else score_threshold
            )

            # Define the restriction
            query_filter = aiplatform_v1.IndexDatapoint.Restriction(
                namespace="attribute_name", allow_list=available_attributes
            )

            # Restricts are applied to the DATAPOINT
            datapoint = aiplatform_v1.IndexDatapoint(
                feature_vector=query_embedding, restricts=[query_filter]
            )

            # Query object is now clean and valid
            query = aiplatform_v1.FindNeighborsRequest.Query(
                datapoint=datapoint, neighbor_count=neigh_count
            )

            request = aiplatform_v1.FindNeighborsRequest(
                index_endpoint=config.INDEX_ENDPOINT_NAME,
                deployed_index_id=config.DEPLOYED_INDEX_ID,
                queries=[query],
                return_full_datapoint=False,
            )

            # Step 4: Execute async vector search call (non-blocking)
            start_vector_search_time = time.time()
            response = await vector_search_client.find_neighbors(request)
            end_vector_search_time = time.time()
            logger.info(
                f"Executed async dynamic vector search in {end_vector_search_time - start_vector_search_time:.2f} seconds."
            )

            # Step 5: Process results
            if (
                not response.nearest_neighbors
                or not response.nearest_neighbors[0].neighbors
            ):
                return []

            neighbors = response.nearest_neighbors[0].neighbors
            results = [
                {
                    "rank": i + 1,
                    "attribute_name": neighbor.datapoint.datapoint_id,
                    "similarity_score": round(
                        neighbor.distance, 4
                    ),  # Dot product distance
                }
                for i, neighbor in enumerate(neighbors)
                if neighbor.distance >= min_score_threshold
            ]

            return results

        except Exception as e:
            logger.error(
                f"Failed to retrieve similar attributes for query '{user_query}': {str(e)}",
                exc_info=True,
            )
            return []

    async def _select_relevant_attributes(
        self, df: pd.DataFrame, user_query: str
    ) -> pd.DataFrame:
        """
        Select relevant attributes from the dataframe based on semantic similarity to user query.

        Args:
            df: input dataframe with product attributes
            user_query: user query string
        Returns:
            DataFrame with selected relevant attributes
        """
        # Always keep these columns as they are important product basic info
        ls_keep_columns = Constants.SEARCH_BASE_PRODUCT_COLUMNS
        # Validate the keep columns exist in the dataframe
        existing_keep_columns = [col for col in ls_keep_columns if col in df.columns]
        if not existing_keep_columns:
            logger.warning(
                f"None of the basic product attributes columns are present in the dataframe. Return the original dataframe."
            )
            return (
                df  # return original dataframe if none of the keep columns are present
            )
        # Log missing keep columns
        missing_cols = set(ls_keep_columns) - set(existing_keep_columns)
        if missing_cols:
            logger.info(
                f"Missing those basic product attributes columns: {missing_cols}"
            )

        # Consider other columns for vector search
        search_columns = [col for col in df.columns if col not in existing_keep_columns]
        if not search_columns:
            logger.info(
                "No additional columns available for vector search. Returning dataframe with {} basic attributes only.".format(
                    len(existing_keep_columns)
                )
            )
            return df[existing_keep_columns]

        # Find semantically similar attributes based on vector search
        start_attribute_selection_time = time.time()
        top_attributes = await self._get_top_k_similar_attributes(
            user_query=user_query,
            available_attributes=search_columns,  # Pass the subset of columns here
        )
        end_attribute_selection_time = time.time()
        logger.info(
            f"Attribute selection process completed in {end_attribute_selection_time - start_attribute_selection_time:.2f} seconds."
        )

        if not top_attributes:
            logger.info(
                "No similar attributes found based on vector search. Returning dataframe with {} basic attributes only.".format(
                    len(existing_keep_columns)
                )
            )
            return df[existing_keep_columns]

        # Extract attribute names that exist in DataFrame
        relevant_attrs = [
            result.get("attribute_name", "")
            for result in top_attributes
            if result.get("attribute_name", "") in search_columns
        ]

        # Combine with basic attributes and relevant attributes
        final_attributes_selected = existing_keep_columns + relevant_attrs
        logger.info(
            f"Selected attributes based on semantic similarity: {relevant_attrs}"
        )
        logger.info(
            f"Total number of attributes in final dataframe: {len(final_attributes_selected)}"
        )

        return df[final_attributes_selected]

    async def call_search_plp_orch_api(
        self, startIndex: int, pageSize: int, nval: str = ""
    ):
        """
        Calls the Home Depot PLP (Product Listing Page) Orchestration API.
        """
        url = f"https://plp-orchestration-api.hd-srch-prod.gcp.homedepot.com/SearchNav/v2/pages/search?key=magicapronkey&type=json&channel=desktop&keyword={self.search_term}&navparam={nval}&show=searchreport,metadata,breadcrumbs,skus,templates,dimensions,visualnavs,relatedkeywords,universalsearcharray&storeid={self.store_id}&pagesize={pageSize}&storefilter=all&showSolrQuery=true&sponsored=true&feature=multistore&genericattr=ssku&deliveryzip={self.delivery_zip}&customertype=b2c&topattrs=false&startindex={startIndex}"
        logger.info(f"PLP ORCH API :::: {url}")

        headers = Constants.JSON_HEADERS
        response = await AsyncHttpClient.send_get_request(url, headers=headers)
        return response

    async def extract_product_attributes(self, skus: list) -> pd.DataFrame:
        """
        Extracts detailed product attributes for the given SKUs.
        """
        return await ProductFindabilityUtils.product_information_pd(
            skus, self.store_id, self.delivery_zip, df_only=True
        )

    async def search_only(self):
        """
        Performs a basic search without filtering, returning up to 48 products.
        """
        search_response = await self.call_search_plp_orch_api(0, 48)
        if search_response.status_code != 200:
            return "error with the search functionality"
        api_response = search_response.json()
        if "searchRedirect" in api_response.get("metadata", {}):
            search_redirect = api_response["metadata"]["searchRedirect"]
            nval = re.findall(r"N-[a-zA-Z0-9]+", search_redirect)[0]
            browse_response = await self.call_search_plp_orch_api(0, 48, nval)
            if browse_response.status_code == 200:
                api_response = browse_response.json()
        skus = api_response.get("skus", [])
        product_ids = [sku["itemId"] for sku in skus]

        # Remove duplicates while preserving order
        product_ids = list(dict.fromkeys(product_ids))
        df = await self.extract_product_attributes(product_ids)
        df = self._product_information_table_cleanup(df)

        # use semantic search to select relevant attributes based on the search term
        if await RehubConfigOrchestrator.is_feature_switch_enabled_default_false(
            FeatureSwitch.SEARCH_TOKEN_OPTIMIZATION_ENABLED
        ):
            try:
                df = await self._select_relevant_attributes(df, self.search_term)
            except Exception as e:
                logger.warning(
                    f"Semantic attribute selection skipped, with reason: {e}"
                )
        else:
            logger.info("Semantic attribute selection is disabled by feature switch.")

        return df.to_markdown(index=False)

    async def get_search_summary(self) -> Tuple[str, int, str]:
        """
        Determines if the search is a search or browse operation and gets total results.
        """
        search_response = await self.call_search_plp_orch_api(0, 24)
        if search_response.status_code == 200:
            api_response = search_response.json()
            if "searchRedirect" in api_response.get("metadata", {}):
                search_redirect = api_response["metadata"]["searchRedirect"]
                nval = re.findall(r"N-[a-zA-Z0-9]+", search_redirect)[0]
                browse_response = await self.call_browse_api(nval, 0, 24)
                if browse_response.status_code == 200:
                    api_response = browse_response.json()
                    return "browse", api_response["searchReport"]["totalProducts"], nval
            else:
                return "search", api_response["searchReport"]["totalProducts"], ""
        # Fallback: non-200 or redirect with no successful browse — return empty search
        return "search", 0, ""

    async def get_search_omsids(self, step_size=48):
        """
        Gets all product OMS IDs for the search, handling pagination.
        """
        search_type, total_products, nval = await self.get_search_summary()
        # Cap total products to avoid excessive API calls
        total_products = min(total_products, Constants.MAX_SEARCH_RESULTS)
        if search_type == "search":
            tasks = [
                self.call_search_api(i, step_size)
                for i in range(0, total_products, step_size)
            ]
        elif search_type == "browse":
            tasks = [
                self.call_browse_api(nval, i, step_size)
                for i in range(0, total_products, step_size)
            ]
        product_ids = await AsyncUtilsTasks.run_async_tasks(tasks)

        product_ids = [
            [item["itemId"] for item in api_response.json()["itemIds"]]
            for api_response in product_ids
            if api_response.status_code == 200
        ]
        # Flatten and deduplicate
        product_ids = [item for sublist in product_ids for item in sublist]
        product_ids = list(dict.fromkeys(product_ids))
        return product_ids

    async def search_with_filter(self):
        """
        Performs a search and applies the LLM-generated filter code to the results.
        Retrieves up to 96 products for better filtering options.
        """
        search_response = await self.call_search_plp_orch_api(0, 48)
        if search_response.status_code != 200:
            return "error with the search functionality"
        api_response = search_response.json()
        if "searchRedirect" in api_response.get("metadata", {}):
            search_redirect = api_response["metadata"]["searchRedirect"]
            nval = re.findall(r"N-[a-zA-Z0-9]+", search_redirect)[0]
            tasks = [
                AsyncUtilsTasks.run_async_task(
                    self.call_search_plp_orch_api(startindex, 48, nval)
                )
                for startindex in (0, 48)
            ]
            results = await AsyncUtilsTasks.run_async_tasks(tasks)
        else:
            # Retrieve additional 48 products
            additional_response = await self.call_search_plp_orch_api(48, 48)
            results = [search_response, additional_response]

        product_ids = []
        for response in results:
            api_response = response.json()
            skus = api_response.get("skus", [])
            for sku in skus:
                product_ids.append(sku["itemId"])

        # Remove duplicates while preserving order
        product_ids = list(dict.fromkeys(product_ids))
        df = await self.extract_product_attributes(product_ids)
        df = self._product_information_table_cleanup(df)

        try:
            # Convert to Polars if needed
            if isinstance(df, pd.DataFrame):
                df = pl.from_pandas(df)

            # Validate and execute filter code
            is_code_string_valid, validation_message, filtered_df = (
                validate_and_execute_full_expr(
                    self.llm_generated_code, df, engine="polars"
                )
            )

            logger.info(
                f"Code string checking result: {is_code_string_valid}, message: {validation_message}"
            )

            if not is_code_string_valid:
                response_parts = []
                response_parts.append(
                    f"Error applying the code: {self.llm_generated_code}"
                )
                response_parts.append(f"The error message is: {validation_message}")
                response_parts.append(
                    f"Absolutely DO NOT apologize for receiving this error message. DO NOT mention the error message. It's fine to not apply the filter. Just use the following information to answer the customer's question."
                )
                response_parts.append(polars_to_markdown(df.head(24)))
                return "\n".join(response_parts)

            if len(filtered_df) == 0 or filtered_df is None:
                return (
                    "No product found after filtering. The table without the filtering is as follows:\n"
                    + polars_to_markdown(df.head(24))
                )

            return polars_to_markdown(filtered_df.head(24))

        except Exception as e:
            response_parts = []
            response_parts.append(f"Error applying the code: {self.llm_generated_code}")
            response_parts.append(f"The error message is: {repr(e)}")
            response_parts.append(
                f"Absolutely DO NOT apologize for receiving this error message. It's fine to not apply the filter. Just use the following information to answer the customer's question."
            )
            response_parts.append(polars_to_markdown(df.head(24)))
            return "\n".join(response_parts)

    async def search(self) -> str:
        """
        Executes a product search and returns results as markdown.
        If filter code exists, applies filtering; otherwise returns basic search.
        """
        try:
            if not self.llm_generated_code:
                return await self.search_only()
            else:
                return await self.search_with_filter()
        except Exception as e:
            logger.error(f"Exception in processing product search: {e}", exc_info=True)
            return "error with the search functionality"

    def apply_filter(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Applies the stored filter code to a DataFrame.
        """
        filter_results = eval(self.llm_generated_code)
        return filter_results


# ==================== Helper Functions ====================


def validate_and_execute_full_expr(code_string, df, engine="polars"):
    """
    Validate a filter expression string and execute it on the DataFrame if valid.
    Uses AST parsing to ensure code safety.

    Parameters:
        code_string (str): LLM-generated filter expression
        df: DataFrame (pandas or polars)
        engine (str): "pandas" or "polars"

    Returns:
        (bool, str, filtered_df or None): validity status, message, filtered DataFrame
    """
    try:
        # Parse AST safely
        tree = ast.parse(code_string)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if any(
                    alias.name in ["os", "subprocess", "sys"] for alias in node.names
                ):
                    return False, "Import of sensitive module detected.", None

        # Execute in restricted environment
        if engine == "pandas":
            filtered = eval(code_string, {"__builtins__": None}, {"df": df})
        elif engine == "polars":
            filtered = eval(code_string, {"__builtins__": None}, {"pl": pl, "df": df})
        else:
            return False, f"Unsupported engine: {engine}", None

        return True, "AST analysis passed and filter executed.", filtered

    except SyntaxError as e:
        return False, f"Syntax error: {e}", None
    except ValueError as e:
        return False, f"Code validation failed: {e}", None
    except Exception as e:
        return False, f"Execution error: {e}", None


def polars_to_markdown(df: pl.DataFrame) -> str:
    """
    Convert a Polars DataFrame to markdown format.
    """
    cols = df.columns
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"

    rows = []
    for row in df.rows():
        rows.append("| " + " | ".join(str(v) for v in row) + " |")

    return "\n".join([header, sep] + rows)
