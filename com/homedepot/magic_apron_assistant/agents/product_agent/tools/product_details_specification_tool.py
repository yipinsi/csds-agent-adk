import logging
import json
import asyncio
import time
import polars as pl
from typing import Dict, Optional, Any
from google.adk.tools import ToolContext, FunctionTool

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    TEMPERATURE,
    MAX_OUTPUT_TOKENS,
    TOP_P,
)
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgentPrompts import SSKU_SQL_PROMPT
from com.homedepot.magic_apron_assistant.agents.product_agent.utils import PreProcessingDataUtils
from com.homedepot.magic_apron_assistant.agents.product_agent.utils.SuperSkuUtils import get_super_sku_child_data, \
    generate_ssku_response, clean_col_name
from com.homedepot.magic_apron_assistant.agents.product_agent.utils.HomeServicesUtils import HomeServicesUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.genai_utils.ModelLoaderUtils import ModelLoaderUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptUtils import PromptUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.external_services.rest.nonproduct.NonProductRetrieverService import (
    NonProductRetrieverService
)
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import (
    PRODUCT_DETAILS_SPECS_QUERY,
    QUESTION_ANSWER_QUERY,
    SERVICE_ADD_ONS_QUERY
)

logger = logging.getLogger(__name__)

async def get_product_information(
    tool_context: ToolContext,
    store_zip: str,
    store_id: str,
    item_id: str,
    ssku: bool = False,
    home_services: bool = False
) -> Dict[str, Any]:
    """
    This tool can retrieve the product information for a given product item ID. Retrieves detailed product information that includes 
    - Specifications and features
    - Product PDF documents and similar content chunks based on user question
    - Previously asked customer Q&A answered by experts
    - Product price, discount and sales information
    - Home Services such as professional installation, assembly, or pro referral services

    Args:
        store_zip (str): The ZIP code of the store or user location.
        store_id (str): The ID of the store to check fulfillment options.
        item_id (str): The product item ID to retrieve fulfillment information for.
        ssku (bool): If True, focuses only on SuperSKU variant information
        home_services (bool): If True, includes home services and professional installation details

    Additional Home Services Handling Instructions:
    - Home Services questions ask whether Home Depot PROVIDES professional installation services.
    - DO NOT set home_services=true for DIY / instruction intent.
    - Distinction:
        - Service intent (home_services=true): "Can you install", "Do you install", "Does Home Depot install", "Can this be professionally installed", "installation cost", "hire someone", "pro referral".
        - DIY intent (home_services=false, use get_project_guide): "How do I install", "How to install", "How install", "How install it", "install steps", "installation instructions", "help me install", "guide me through installing".
    - Ambiguous short queries containing 'how' + 'install' (e.g., 'how install it') MUST be treated as DIY (home_services=false).
    - Presence of the word 'install' alone is NOT sufficient to set home_services=true.
    - If no relevant results are found, immediately call *get_product_search* with appropriate search term, do not ask the customer for permission before using the search tool. Always run the search directly and present results
    - Service Intent Examples (home_services=true):
        - "Can this be professionally installed?"
        - "How much does installation cost for this item?"
        - "Do you offer assembly services?"
        - "Can I hire someone to install this?"
        - "Is pro referral available for this product?"
        - "What installation options are available?"
    - DIY Examples (home_services=false, use get_project_guide):
        - "How do I install this?"
        - "How install it"
        - "Installation instructions?"
        - "Install steps?"
        - "Help me install this"

    Additional SSKU (Super SKU) Handling Instructions:
    - This tool can also retrieve SSKU-specific requests.
    - SSKU questions reference product attributes such as:
    color, size, height, width, swing direction, material, finish, or package quantity.
    - If the user question involves these attributes, set `"ssku": true` in the tool arguments.
    - Otherwise, set `"ssku": false`.
    - Examples:
        - "Show me in oak for the type wall bridge and height 36 inch" → { "item_id": "123456789", "ssku": true }
        - "Show me in white and left swing" → { "item_id": "123456789", "ssku": true }
        - "Show me in blue and 35 inch" → { "item_id": "123456789", "ssku": true }
        - "Show me all the variants for this product" → { "item_id": "123456789", "ssku": true }
        - "Do you have it in black?" → { "item_id": "123456789", "ssku": true }
        - "Need in black and right swing" → { "item_id": "123456789", "ssku": true }
        - "Do you have it in black, 72 in height and 20 inch width" → { "item_id": "123456789", "ssku": true }
        - "Tell me the specifications" → { "item_id": "123456789", "ssku": false }
        - "What's the price and features?" → { "item_id": "123456789", "ssku": false }"

    Returns:
        Dict[str, Any]: Comprehensive product information including specs, PDF docs, Q&A, and service options

    Example:
        >>> get_product_information(store_zip="12345", store_id="001", item_id="987654321", ssku=False, home_services=True)
    """
    headers = Constants.GRAPHQL_HEADERS
    url = ConfigurationManagerUtils.get_service_url(service_name="product-information-edge")
    try:
        tool_context.state["intent"].append(Constants.INTENT_PRODUCT_INFO)
        # Extract parameters from tool context state
        user_question = tool_context.state.get('user_question', '')

        # Log the request
        logger.info(
            f"[get_product_information] Fetching product details for OMS_ID: {item_id}, Store_ID: {store_id}, "
            f"Store_ZIP: {store_zip}, Question: {user_question}, SSKU: {ssku}, home_services: {home_services}"
        )

        product_specification_vars = {
            "itemId": item_id,
            "storeId": store_id,
            "zipCode": store_zip,
        }

        # === Parallelize feature switch checks ===
        (
            pdf_enabled,
            product_query_enabled,
            super_sku_enabled,
            home_services_enabled,
        ) = await asyncio.gather(
            RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.NON_PRODUCT_VECTORSTORE_PDF_ENABLED
            ),
            RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED
            ),
            RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.SUPER_SKU_ENABLED
            ),
            RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.HOME_SERVICES_ENABLED
            )
        )


        # create async tasks
        tasks = {}

        if ssku and super_sku_enabled:

            tool_context.state["intent"].append(Constants.INTENT_SUPER_SKU)
            # ONLY run SSKU task
            tasks["super_sku_task"] = AsyncUtilsTasks.run_async_task(
                get_super_sku_information(item_id, store_id, store_zip, user_question)
            )
        else:
            # Run normal product details tasks
            if pdf_enabled:
                tasks["pdf_vector_store_api_task"] = AsyncUtilsTasks.run_async_task(
                    NonProductRetrieverService.retrieve_non_products(
                        query=user_question, omsids=[item_id], doc_type="pdf"
                    )
                )

            if product_query_enabled:
                tasks["product_info_api_task"] = AsyncUtilsTasks.run_async_task(
                    AsyncHttpClient.fetch_data(
                        url=url,
                        payload={"query": PRODUCT_DETAILS_SPECS_QUERY,
                                 "variables": product_specification_vars},
                        headers=headers
                    ),
                )
            if home_services and home_services_enabled and item_id and item_id.strip().lower() != 'none':

                tool_context.state["intent"].append(Constants.INTENT_HOME_SERVICES)

                tasks["service_add_on_task"] = AsyncUtilsTasks.run_async_task(
                    AsyncHttpClient.fetch_data(
                        url=url,
                        payload={"query": SERVICE_ADD_ONS_QUERY,
                                 "variables": product_specification_vars},
                        headers=headers
                    ),
                )

        # Run previously asked Q&A
        tasks["product_qna_task"] = AsyncUtilsTasks.run_async_task(
            get_product_qna(item_id, store_id, store_zip, user_question)
        )

        # Run async tasks to retrieve everything in parallel
        task_results = await AsyncUtilsTasks.run_async_tasks(list(tasks.values()))
        results = {key: value for key, value in zip(tasks.keys(), task_results)}

        pdf_vector_store_api_result = results.get('pdf_vector_store_api_task')
        product_qna_result = json.dumps(results['product_qna_task'], default=str)

        # --- Process results ---
        product_info_api_result = {}

        if ssku and super_sku_enabled:
            super_sku_result = results.get("super_sku_task")
            return {"super_sku": super_sku_result}
        else:
            # PDF processing
            pdf_content_context_chunks = ""
            pdf_vector_store_api_result = results.get('pdf_vector_store_api_task')
            if pdf_vector_store_api_result:
                pdf_parent_chunks = pdf_vector_store_api_result.get("parent_chunks", {})
                for chunk_value in pdf_parent_chunks.values():
                    if isinstance(chunk_value, dict):
                        pdf_content_context_chunks += chunk_value.get("context", "")

            # process product information API result
            if results.get('product_info_api_task'):
                product_info_api_result = results['product_info_api_task'].json()
                product_info_api_result = await PreProcessingDataUtils.organize_product(
                    product_info_api_result,
                    drop_nulls=False,
                    keep_html_in_bullets=True,
                    include_raw=False,
                    home_services=home_services,
                )

            service_add_on_result = {}
            if results.get('service_add_on_task'):
                service_add_on_result = results['service_add_on_task'].json()
                service_add_on_result = await HomeServicesUtils.organize_service_add_on(
                    service_add_on_result)

            # add PDF and QnA content to product information
            if product_info_api_result:
                product = product_info_api_result.setdefault('product', {})
                product['pdf_info'] = pdf_content_context_chunks
                product['product_qna'] = product_qna_result
                product['additional_home_services'] = service_add_on_result

                if home_services and home_services_enabled:
                    # Add guardrail check for home services URLs
                    has_valid_home_services_url = False

                    # Check homeservices first
                    installation_services = product.get('installation_services', {})
                    if installation_services and isinstance(installation_services, dict):
                        home_service_url_info = installation_services.get('home_service_url_info', {})
                        if isinstance(home_service_url_info, dict):
                            service_url = home_service_url_info.get('service_url', '')
                            if service_url and service_url != 'NotAvailable':
                                has_valid_home_services_url = True

                    # Check additional_home_services (pro referral, assembly, etc.)
                    if not has_valid_home_services_url:
                        additional_home_services = product.get('additional_home_services', {})
                        if additional_home_services and isinstance(additional_home_services, dict):
                            for service_key, service_data in additional_home_services.items():
                                if isinstance(service_data, dict):
                                    home_service_url_info = service_data.get('home_service_url_info', {})
                                    if isinstance(home_service_url_info, dict):
                                        service_url = home_service_url_info.get('service_url', '')
                                        if service_url and service_url != 'NotAvailable':
                                            has_valid_home_services_url = True
                                            break

                    # Add metadata guardrail if no valid home services URL found
                    if not has_valid_home_services_url:
                        if 'home_services_metadata' not in product:
                            product['home_services_metadata'] = {}
                        product['home_services_metadata'][
                            'notice'] = 'No installation_services found or service_url is NotAvailable; do not fabricate any Home Depot service URL or generic service links.'

        return product_info_api_result

    except json.JSONDecodeError:
        logger.error("Error in Product Agent Tool: get_product_information.Error decoding JSON response from API", exc_info=True)
        return {"error": "Invalid JSON response from API"}

    except Exception as e:
        logger.error(f"Error in Product Agent Tool: get_product_information. Error fetching product details: {str(e)}", exc_info=True)
        return {"error": "Failed to retrieve product details"}


async def get_product_qna(oms_id: str, store_id: str, store_zip: str, question: str) -> dict:
    """
    Formats the previously asked question and answer into a dictionary.
    """
    headers = Constants.GRAPHQL_HEADERS
    url = ConfigurationManagerUtils.get_service_url(service_name="questions-answers")

    # === Parallelize feature switch checks ===
    (vector_qna_enabled, qna_query_enabled) = await asyncio.gather(
        RehubConfigOrchestrator.is_feature_switch_enabled(
            FeatureSwitch.NON_PRODUCT_VECTORSTORE_QNA_ENABLED
        ),
        RehubConfigOrchestrator.is_feature_switch_enabled(
            FeatureSwitch.QUESTION_ANSWER_QUERY_ENABLED
        ),
    )

    if vector_qna_enabled is True:
        # Log the request
        logger.info(
            f"[get_product_information] Fetching product Q&A from vectorstore for OMS_ID: {oms_id}, "
            f"Store_ID: {store_id}, Store_ZIP: {store_zip}, Question: {question}"
        )
        # Retrieve Q&A non-product vector store using vector similarity search
        qna_content_context = {}
        qna_vector_store_retrieval_result = await NonProductRetrieverService.retrieve_non_products(
            query=question, omsids=[oms_id], doc_type="qna"
        )

        # Format Q&A retrieval chunks
        if qna_vector_store_retrieval_result:
            qna_parent_chunks = qna_vector_store_retrieval_result.get("parent_chunks", {})
            if qna_parent_chunks:
                for idx, (chunk_id, chunk_value) in enumerate(qna_parent_chunks.items()):
                    if isinstance(chunk_value, dict):
                        qna_content = chunk_value.get("context", "")
                        qna_content_context[f"Question#{idx + 1}"] = qna_content

        return qna_content_context

    elif qna_query_enabled is True:
        # Log the request
        logger.info(
            f"[get_product_information] Fetching product Q&A for OMS_ID: {oms_id}, Store_ID: {store_id}, "
            f"Store_ZIP: {store_zip}, Question: {question}"
        )
        question_answers_vars = {
            "itemId": oms_id,
            "pagesize": 20,
            "startindex": 1,
        }

        # Make the async API call to retrieve Q&A details
        api_result = await AsyncHttpClient.fetch_data(
            url=url,
            payload={"query": QUESTION_ANSWER_QUERY, "variables": question_answers_vars},
            headers=headers
        )

        # Extract JSON response
        response_data = api_result.json()

        # Format the Q&A data using a utility function
        qna_content_context = DataFormatUtils.format_qna_data(response_data)
        return qna_content_context
    else:
        # No QnA feature switch enabled
        logger.info(
            f"[get_product_information] Product Q&A switch disabled for OMS_ID: {oms_id}, Store_ID: {store_id}, "
            f"Store_ZIP: {store_zip}, Question: {question}"
        )
        return {}


async def get_super_sku_information(item_id: str, store_id: str, store_zip: str, question: str):
    """
    Retrieves product variations (SuperSKU) and filters them based on user question using LLM.
    Returns structured response with matched products and links.
    """
    try:
        start_time = time.time()

        # STEP 1: Fetch SuperSKU Child Data
        super_sku_child_data = await get_super_sku_child_data(item_id)
        if not super_sku_child_data:
            logger.info(f"[get_product_information] No SuperSKU data found for OMS ID: {item_id}")
            return {
                "summary_answer": "We don't have any additional attributes or variants available for this product right now.",
                "recommended_sku": []
            }

        # STEP 2: Convert to DataFrame & Create Attribute Summary
        # Using Polars for better performance
        df = pl.DataFrame(super_sku_child_data)
        df = df.rename({col: clean_col_name(col) for col in df.columns})
        varying_cols = [
            col for col in df.columns
            if df.select(pl.col(col).n_unique()).item() > 1
        ]
        df = df.select(varying_cols)

        # Create summary dictionary for object-like columns (assumed to be pl.Utf8)
        summary_dict = {
            col: sorted(df.select(pl.col(col)).drop_nulls().unique().to_series().to_list())
            for col in df.columns
            if df.schema[col] == pl.Utf8 and col not in ["product_id", "super_sku"]
        }

        # STEP 3: LLM Call (SSKU_SQL_PROMPT)
        model_name_override = RequestContext.get_effective_model_name()
        model = ModelLoaderUtils.load_model(model_name_override, TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)

        prompt_input = {"question": question, "summary_dict": summary_dict}
        ssku_llm_response = await PromptUtils.process_prompt_with_model(
            model=model, prompt_input=prompt_input, prompt_template=SSKU_SQL_PROMPT
        )

        logger.info(f"[get_product_information] SuperSKU LLM Response: {ssku_llm_response}")

        # STEP 4: Generate Final Response
        latency_ms = (time.time() - start_time) * 1000
        logger.info(f"[get_product_information] Time taken for SSKU Response: {latency_ms:.2f} ms")
        super_sku_response = await generate_ssku_response(ssku_llm_response, super_sku_child_data, store_id, store_zip)
        return super_sku_response

    except Exception as e:
        logger.error(f"[get_product_information] Error fetching SuperSKU details: {str(e)}", exc_info=True)
        return {"error": "An error occurred while retrieving the SuperSKU. Please try again later."}