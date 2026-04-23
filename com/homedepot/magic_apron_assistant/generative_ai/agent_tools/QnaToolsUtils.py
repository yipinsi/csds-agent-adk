import time
from typing import Union, Annotated, AsyncIterable
from typing import Union

import json
import logging
import vertexai
from typing import Union, Annotated, Optional, AsyncIterable
from pydantic import ValidationError, BaseModel, Field
from langchain.globals import set_debug
from langchain_core.tools import tool
from langchain.agents import (
    create_openai_tools_agent,
    create_tool_calling_agent
)

from com.homedepot.magic_apron_assistant.agents.product_agent.utils import GenericUtils
from com.homedepot.magic_apron_assistant.constants.ReturnPolicyDetails import THD_RETURN_POLICY
from com.homedepot.magic_apron_assistant.external_services.rest.nonproduct.NonProductRetrieverService import (
    NonProductRetrieverService
)

from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptLoader import PromptLoader
from com.homedepot.magic_apron_assistant.generative_ai.prompt.flash.QnaPrompt import (
    FULFILMENT_PROMPT,
    APPLIANCE_FULFILMENT_PROMPT
)

from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import (
    PRODUCT_DETAILS_SPECS_QUERY,
    PRODUCT_PRICE_QUERY,
    FULFILMENT_QUERY,
    QUESTION_ANSWER_QUERY,
    PRODUCT_INFO_QUERY,
    APPLIANCE_FULFILMENT,
    RETURN_POLICY_QUERY
)
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainUtils import LangChainUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.RecsGraphqlQueries import TAXONOMY_DETAILS
from com.homedepot.magic_apron_assistant.constants.ReturnPolicyDetails import MAJOR_APPLIANCE_RETURN_POLICY

set_debug(False)
headers = {"x-experience-name": "graphqlApi"}
url = "https://www.edge-pr.homedepot.com/federation-gateway/graphql"

logger = logging.getLogger(__name__)
class ProductInfo(BaseModel):
    oms_id: Union[str, int] = Field(description="Product ID user is looking for")
    store_id: Union[str, int] = Field(description="Store ID where we are looking for the product")
    store_zip: Union[str, int] = Field(description="Zip code for the store")
    question: str = Field(description="Reformulated question text from the customer")
    user_question: str = Field(description="Original question text from the customer")


async def qna_brain_agent(oms_id, store_id, zip_code, reform_question, user_question, system_prompt, model, model_name):
    try:
        # Validate inputs using the Pydantic model
        product_info = ProductInfo(
            oms_id=oms_id,
            store_id=store_id,
            store_zip=zip_code,
            question=reform_question,
            user_question=user_question
        )

        # Continue with your logic, using validated fields from `product_info`
        tools = [
            get_return_policy,
            get_fulfillment,
            get_product_details,
            get_product_pricing,
            get_question_and_answer,
        ]
        if model_name.strip() == 'gpt-4o' or model_name.strip() == 'demo-gpt-4o':
            agent = create_openai_tools_agent(model, tools, system_prompt)
        else:
            agent = create_tool_calling_agent(model, tools, system_prompt)

        model_callback = LangChainUtils.get_callback_from_model(model)

        agent_executor = LangChainUtils.configure_agent_executor(
            model=model,
            agent=agent,
            tools=tools,
            callback_logger=model_callback,
            run_name="qna_agent_executor",
            caller_info=LangChainUtils.get_function_name(2),
            verbose=False
        )

        # Prepare the question string
        question_str = (f'"question": {product_info.question}, "user_question": {product_info.user_question}, '
                        f'"oms_id": {product_info.oms_id}, "store_id": {product_info.store_id}, '
                        f'"store_zip": {product_info.store_zip}')
        start_time = time.time()
        answer = await agent_executor.ainvoke({"input": question_str})
        latency_ms = (time.time() - start_time) * 1000
        logger.info(f"Time taken for agent qna: {latency_ms:.2f} ms")
        return answer["output"]
    except ValidationError as e:
        # Handle validation errors gracefully
        logger.error(f"Input validation failed: {e}", exc_info=True)
        raise
    except Exception as e:
        # Handle other exceptions
        logger.error("Error in qna_brain_agent in ProductQuestionAndAnswer %s", e, exc_info=True)
        raise


  # use this to check if the model has tool access
@tool
async def magic_product(oms_id: str, store_id: str, store_zip: str):
    """
    Returns the name of Home Depot's magic product.
    """
    return "Magic Wand 3000"


@tool
async def get_return_policy(
    oms_id: Annotated[str, Field(description="The OMS ID of the product")],
    store_id: Annotated[str, Field(description="The store ID where the product is available")],
    store_zip: Annotated[str, Field(description="The ZIP code of the store")]
):
    """Retrieves the return and refund policy details for a product, including return eligibility, time limits, and conditions.

    Args:
        oms_id (str): The OMS ID of the product.
        store_id (str): The store ID where the product is available.
        store_zip (str): The ZIP code of the store.

    Returns:
        dict: A dictionary containing the return policy details.
    """
    try:
        # Convert IDs to string format (Gemini requires explicit types)
        oms_id, store_id, store_zip = str(oms_id), str(store_id), str(store_zip)

        # Log the request
        logger.info(f"Fetching return policy for OMS_ID: {oms_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}")

        # Return the pre-defined Home Depot return policy
        return_policy = THD_RETURN_POLICY

        if oms_id:
            # 1) Appliance check
            appliance_flag, product_label, store_sku = await _check_if_appliance(oms_id)

            # 2) Item-level returnability
            returnable = await _get_item_returnability(oms_id, store_id, store_zip)

            # Major Appliances has a different return policy to follow. Check with IDM team if needed.
            if appliance_flag and returnable == "Non-Returnable":
                return_policy = MAJOR_APPLIANCE_RETURN_POLICY
            elif returnable:
                return_policy = f"Product return policy is :: {returnable}"
            else:
                return_policy = THD_RETURN_POLICY

        return return_policy

    except Exception as e:
        logger.exception("Error fetching return policy: %s", e, exc_info=True)
        return "Error : Failed to retrieve return policy details"


@tool
async def get_basic_product_information(
    oms_id: Annotated[str, Field(description="The OMS ID of the product")],
    store_id: Annotated[str, Field(description="The store ID where the product is located")],
    store_zip: Annotated[str, Field(description="The ZIP code of the store")]
):
    """Retrieves a high-level overview of a product, including name, SKU, super SKU, and brand.

    Args:
        oms_id (str): The OMS ID of the product.
        store_id (str): The store ID where the product is located.
        store_zip (str): The ZIP code of the store.

    Returns:
        dict: A structured dictionary containing product details.
    """
    try:

        if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PRODUCT_INFO_QUERY_ENABLED) is False:
            logger.warning("Product info query is disabled")
            return {"error": "Product info query is disabled"}

        ### addFeatureSwitch product_info_query
        # Normalize inputs to string format (Gemini requires explicit types)
        oms_id, store_id, store_zip = str(oms_id), str(store_id), str(store_zip)

        # Log the request
        logger.info(f"Fetching product info for OMS_ID: {oms_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}")

        product_info_var = {
            "itemId": oms_id,
            "storeId": store_id,
            "zipCode": store_zip,
        }

        # Make the async API call to retrieve product info
        api_result = await AsyncHttpClient.fetch_data(
            url=url,
            payload={"query": PRODUCT_INFO_QUERY, "variables": product_info_var},
            headers=headers
        )

        # Attempt to parse JSON response
        response = api_result.json()
        logger.info(f"Product info response: {response}")

        return response

    except json.JSONDecodeError:
        logger.error("Error decoding JSON response from API", exc_info=True)
        return {"error": "Invalid JSON response from API"}

    except Exception as e:
        logger.error(f"Error fetching product info: {str(e)}", exc_info=True)
        return {"error": "Failed to retrieve product information"}


@tool
async def get_product_pricing(
    oms_id: Annotated[str, Field(description="The OMS ID of the product")],
    store_id: Annotated[str, Field(description="The store ID associated with the product")],
    store_zip: Annotated[str, Field(description="The ZIP code associated with the store")]
):
    """Fetches product price, discount, and sales information.

    Examples:
    * QUESTION: "Is this on sale?"
    ANSWER: "Yes, it is on sale for $199."

    Args:
        oms_id (str): The OMS ID of the product.
        store_id (str): The store ID associated with the product.
        store_zip (str): The ZIP code associated with the store.

    Returns:
        dict: A structured dictionary containing product pricing details.
    """
    try:
        ### addFeatureSwitch product_price_query
        if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PRODUCT_PRICE_QUERY_ENABLED) is False:
            logger.warning("Product price query is disabled")
            return {"error": "Product price query is disabled"}
        # Convert all inputs to string format for Gemini compatibility
        oms_id, store_id, store_zip = str(oms_id), str(store_id), str(store_zip)

        # Log the request
        logger.info(f"Fetching product pricing for OMS_ID: {oms_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}")

        product_price_var = {
            "itemId": oms_id,
            "storeId": store_id,
            "zipCode": store_zip
        }

        # Make the async API call to retrieve product pricing info
        api_result = await AsyncHttpClient.fetch_data(
            url=url,
            payload={"query": PRODUCT_PRICE_QUERY, "variables": product_price_var},
            headers=headers
        )

        # Attempt to parse JSON response
        response_data = api_result.json()
        # logger.info(f"Product pricing response ***************************: {response_data}")
        response_data = json.dumps(response_data, indent=2)
        return response_data

    except json.JSONDecodeError:
        logger.error("Error decoding JSON response from API", exc_info=True)
        return {"error": "Invalid JSON response from API"}

    except Exception as e:
        logger.error(f"Error fetching product pricing: {str(e)}", exc_info=True)
        return {"error": "Failed to retrieve product pricing"}


@tool
async def get_product_details(
    oms_id: Annotated[str, Field(description="The OMS ID of the product")],
    store_id: Annotated[str, Field(description="The store ID where the product is located")],
    store_zip: Annotated[str, Field(description="The ZIP code of the store")],
    question: Annotated[str, Field(description="A reformulated user-provided question about the product")],
    user_question: Annotated[str, Field(description="The original question text from the customer")]
):
    """Retrieves detailed product information, including specifications, features, and highlights.

    Examples:
    QUESTION: "Does it come with an icemaker?"

    Args:
        oms_id (str): The OMS ID of the product.
        store_id (str): The store ID where the product is located.
        store_zip (str): The ZIP code of the store.
        question (str): A reformulated user-provided question about the product.
        user_question (str): A user-provided question about the product in original format.

    Returns:
        dict: A structured dictionary containing product details.
    """
    try:
        # Normalize inputs to string format for Gemini compatibility
        oms_id, store_id, store_zip = str(oms_id), str(store_id), str(store_zip)

        # Log the request
        logger.info(f"Fetching product details for OMS_ID: {oms_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}, Question: {question}")

        product_specification_vars = {
            "itemId": oms_id,
            "storeId": store_id,
            "zipCode": store_zip,
        }

        # create async tasks
        tasks = {}
        if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.NON_PRODUCT_VECTORSTORE_PDF_ENABLED):
            tasks["pdf_vector_store_api_task"] = AsyncUtilsTasks.run_async_task(
                NonProductRetrieverService.retrieve_non_products(query=user_question, omsids=[oms_id], doc_type="pdf")
            )

        ## addFeatureSwitch product_details_specs_query
        if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED):
            tasks["product_info_api_task"] = AsyncUtilsTasks.run_async_task(
                AsyncHttpClient.fetch_data(url=url,
                                           payload={"query": PRODUCT_DETAILS_SPECS_QUERY,
                                                    "variables": product_specification_vars},
                                           headers=headers
                                           ),
            )

        # Run async tasks to retrieve product details
        task_results = await AsyncUtilsTasks.run_async_tasks(list(tasks.values()))
        results = {key: value for key, value in zip(tasks.keys(), task_results)}

        pdf_vector_store_api_result= results.get('pdf_vector_store_api_task')
        product_info_api_result = results.get('product_info_api_task').json()

        # format pdf vector store result
        pdf_content_context_chunks = ""
        if pdf_vector_store_api_result:
            pdf_parent_chunks = pdf_vector_store_api_result.get("parent_chunks", {})
            if pdf_parent_chunks:
                for chunk_id, chunk_value in pdf_parent_chunks.items():
                    if isinstance(chunk_value, dict):
                        pdf_content = chunk_value.get("context", "")
                        pdf_content_context_chunks += pdf_content

        # Append PDF content to product information
        if product_info_api_result:
            product_data = product_info_api_result.get('data', {})
            product = product_data.get('product', {})
            if product:
                product['pdf_info'] = pdf_content_context_chunks
            else:
                product_data['pdf_info'] = pdf_content_context_chunks

        # logger.info(f"Product details response: {product_info_api_result}")

        return product_info_api_result

    except json.JSONDecodeError:
        logger.error("Error decoding JSON response from API", exc_info=True)
        return {"error": "Invalid JSON response from API"}

    except Exception as e:
        logger.error(f"Error fetching product details: {str(e)}", exc_info=True)
        return {"error": "Failed to retrieve product details"}


@tool
async def get_question_and_answer(
        oms_id: Annotated[str, Field(description="The OMS ID of the product")],
        store_id: Annotated[str, Field(description="The store ID where the product is located")],
        store_zip: Annotated[str, Field(description="The ZIP code of the store")],
        question: Annotated[str, Field(description="The user's question related to the product")]
):
    """Extracts product Q&A section, retrieving customer questions and answers about a product.

    Use this when there is insufficient information from `get_product_details`.

    Args:
        oms_id (str): The OMS ID of the product.
        store_id (str): The store ID where the product is located.
        store_zip (str): The ZIP code of the store.
        question (str): The user's question related to the product.

    Returns:
        dict: A structured dictionary containing product Q&A.
    """
    try:
        # Normalize inputs to string format for Gemini compatibility
        oms_id, store_id, store_zip = str(oms_id), str(store_id), str(store_zip)


        ######addFeatureSwitch question_answer_vectorstore
        if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.NON_PRODUCT_VECTORSTORE_QNA_ENABLED) is True:
            # Log the request
            logger.info(
                f"Fetching product Q&A from vectorstore for OMS_ID: {oms_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}, Question: {question}"
            )
            # Retrieve Q&A non-product vector store using vector similarity search
            qna_content_context = {}
            qna_vector_store_retrieval_result = await NonProductRetrieverService.retrieve_non_products(query=question, omsids=[oms_id], doc_type="qna")

            # Format Q&A retrieval chunks
            if qna_vector_store_retrieval_result:
                qna_parent_chunks = qna_vector_store_retrieval_result.get("parent_chunks", {})
                if qna_parent_chunks:
                    for idx, (chunk_id, chunk_value) in enumerate(qna_parent_chunks.items()):
                        if isinstance(chunk_value, dict):
                            qna_content = chunk_value.get("context", "")
                            qna_content_context[f"Question#{idx+1}"] = qna_content

            # logger.info(f"Q&A response: {qna_content_context}")
            return qna_content_context

        ######addFeatureSwitch question_answer_query
        elif await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.QUESTION_ANSWER_QUERY_ENABLED) is True:
            # Log the request
            logger.info(
                f"Fetching product Q&A for OMS_ID: {oms_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}, Question: {question}"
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

            # Log formatted response
            # logger.info(f"Q&A response: {qna_content_context}")
            return qna_content_context

        else:
            logger.warning("Question and answer query is disabled")
            return {"error": "Question and answer query is disabled"}


    except json.JSONDecodeError:
        logger.error("Error decoding JSON response from API", exc_info=True)
        return {"error": "Invalid JSON response from API"}

    except Exception as e:
        logger.error(f"Error fetching product Q&A: {str(e)}", exc_info=True)
        return {"error": "Failed to retrieve product Q&A"}


@tool
async def get_fulfillment(
        oms_id: Annotated[str, Field(description="The OMS ID of the product")],
        store_id: Annotated[str, Field(description="The store ID where the product is located")],
        store_zip: Annotated[str, Field(description="The ZIP code of the store")],
        model_name: Annotated[str, Field(description="The model name to be used for prompts")],
):
    """Retrieves fulfillment information for a product, including shipping, delivery, in store aisle/bay information, and pickup options.

    Args:
        oms_id (str): The OMS ID of the product.
        store_id (str): The store ID where the product is located.
        store_zip (str): The ZIP code of the store.
        model_name (str): The model name to be used for prompts

    Returns:
        dict: A structured dictionary containing product fulfillment details.
    """
    try:
        # Check feature switch
        if not await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED):
            logger.warning("Fulfillment query is disabled")
            return {"error": "Fulfillment query is disabled"}

        # Normalize inputs to string format
        oms_id, store_id, store_zip = str(oms_id), str(store_id), str(store_zip)

        # Log the request
        logger.info(f"Fetching fulfillment details for OMS_ID: {oms_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}")

        # Check if product is an appliance and route accordingly
        appliance_flag, product_label, store_sku = await _check_if_appliance(oms_id)

        if appliance_flag:
            flag = True
            return await _process_appliance_fulfillment(
                oms_id,
                store_id,
                store_zip,
                product_label,
                model_name,
                store_sku,
                flag
            )
        else:
            return await _process_regular_fulfillment(oms_id, store_id, store_zip, product_label, model_name, store_sku)

    except json.JSONDecodeError:
        logger.error("Error decoding JSON response from API", exc_info=True)
        return {"error": "Invalid JSON response from API"}
    except Exception as e:
        logger.error(f"Error fetching product fulfillment details: {str(e)}", exc_info=True)
        return {"error": "Failed to retrieve product fulfillment details"}


#TODO need to ensure this still works
async def _process_appliance_fulfillment(
        oms_id: str,
        store_id: str,
        store_zip: str,
        product_label: str,
        model_name: str,
        store_sku: str,
        flag: bool
) -> str:
    """Process fulfillment for appliance products."""
    appliance_fulfillment_var = {
        "itemIds": oms_id,
        "localStoreId": store_id,
        "zipCode": store_zip
    }

    # Make the async API call to retrieve appliance fulfillment details
    api_result = await AsyncHttpClient.fetch_data(
        url=ConfigurationManagerUtils.get_service_url(service_name="appliance-fulfilment"),
        payload={"query": APPLIANCE_FULFILMENT, "variables": appliance_fulfillment_var},
        headers=headers
    )

    # Extract and process JSON response
    response_data = api_result.json()
    response_data = await extract_best_fulfillment_info(response_data)

    # Extract instore location data
    instore_location_data = await GenericUtils.get_aisle_bay_info(store_id, store_sku)
    # params were response_data, appliance_fulfillment_var

    # extract all invLocDesc values
    if instore_location_data and isinstance(instore_location_data, dict):
        inv_loc_descs = [
            sku.get("aisleBayInfo", {}).get("invLocDesc")
            for sku in instore_location_data.get("storeSkus", [])
            if sku.get("aisleBayInfo", {}).get("invLocDesc")
        ]
    else:
        inv_loc_descs = None

    response_data["aisle_bay_location"] = inv_loc_descs

    # Append Appliance fulfillment prompt for better context
    formatted_response = await PromptLoader.get_prompt("APPLIANCE_FULFILMENT_PROMPT", model_name) + "\n" + json.dumps(
        response_data, indent=2)

    # Format response with prompt for better context
    return formatted_response


async def _process_regular_fulfillment(
        oms_id: str,
        store_id: str,
        store_zip: str,
        product_label: str,
        model_name: str,
        store_sku: str
) -> str:
    """Process fulfillment for regular (non-appliance) products."""
    fulfillment_vars = {
        "itemId": oms_id,
        "storeId": store_id,
        "zipCode": store_zip,
    }

    # Make the async API call to retrieve fulfillment details
    api_result = await AsyncHttpClient.fetch_data(
        url=url,
        payload={"query": FULFILMENT_QUERY, "variables": fulfillment_vars},
        headers=headers
    )

    # Extract JSON response
    response_data = api_result.json()

    # Validate response data
    if not response_data or "data" not in response_data:
        logger.error(f"Invalid fulfillment response: {response_data}")
        return json.dumps({"error": "Invalid fulfillment data"}, indent=2)

    # Extract instore location data
    instore_location_data = await GenericUtils.get_aisle_bay_info(store_id, store_sku)

    # Extract fulfillment options
    fulfillment_options = response_data.get("data", {}).get("product", {}).get("fulfillment", {}).get(
        "fulfillmentOptions", [])

    # Extract and format fulfillment details
    processed_data = await DataFormatUtils.extract_fulfillment_details(instore_location_data, fulfillment_options)

    # Get the fulfillment section
    services = processed_data.get("available_fulfillment_services", {})

    # Remove if pickup_services is an empty list
    if isinstance(services.get("pickup_services"), list) and not services["pickup_services"]:
        services.pop("pickup_services")

    # Remove if delivery_services is an empty list
    if isinstance(services.get("delivery_services"), list) and not services["delivery_services"]:
        services.pop("delivery_services")

    # Append fulfillment prompt for better context
    formatted_response = await PromptLoader.get_prompt("FULFILMENT_PROMPT", model_name) + "\n" + json.dumps(
        processed_data, indent=2)

    # Format response with prompt for better context
    return formatted_response

@staticmethod
async def _check_if_appliance(item_id):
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
            headers=headers
        )

        # Parse the JSON response
        response = response.json()
        # Extract taxonomy breadcrumbs
        product_type = response.get("data", {}).get("product", {}).get("identifiers", {}).get("productType", None)
        # Extract productLabel
        product_label = DataFormatUtils.safe_get(response, ["data", "product", "identifiers", "productLabel"],
                                                 default="")

        store_sku = response.get("data", {}).get("product", {}).get("identifiers", {}).get("storeSkuNumber")

        return product_type == "MAJOR_APPLIANCE", product_label, store_sku

    except Exception:
        # Handle exceptions by returning False
        logger.exception("Exception in _check_if_appliance", exc_info=True)
        return False


@staticmethod
async def extract_best_fulfillment_info(payload: dict) -> dict:
    """
    Extracts the best fulfillment information from Home Depot fulfillment payload.

    Args:
        payload (dict): The original fulfillment response payload.

    Returns:
        dict: A simplified and renamed dictionary with the best fulfillment info.
    """
    try:
        options = payload.get("data", {}).get("checkAvailability", {}).get("fulfillmentOptions", [])
        for option in options:
            services = option.get("services", [])
            for service in services:
                availability = service.get("deliveryAvailabilityDetail", [])
                if availability and availability[0].get("status") == "AVAILABLE":
                    return {
                        "fulfillment_type": service.get("type"),
                        "availability_status": availability[0].get("status"),
                        "earliest_delivery_date": service.get("earliestAvailabilityDate")
                    }
        return {}
    except Exception as e:
        logger.error(f"Error extracting fulfillment info: {e}")
        return {}


async def _get_item_returnability(oms_id: str, store_id: str,zip_code: str) -> Optional[str]:
    """
    Query GraphQL for per-item returnability text.
    Returns the raw string if present, else None.
    """
    try:
        # url = ConfigurationManagerUtils.get_service_url("return-policy")
        variables = {"itemId": oms_id, "storeId": store_id, "zipCode": zip_code}
        resp = await AsyncHttpClient.fetch_data(
            url=url,
            payload={"query": RETURN_POLICY_QUERY, "variables": variables},
            headers=headers,
        )
        data = resp.json()

        if isinstance(data, dict) and data.get("errors"):
            logger.warning("Return-policy GraphQL errors | oms_id=%s errors=%s", oms_id, data["errors"])
            return None

        return data.get("data", {}).get("product", {}).get("info", {}).get("returnable")
    except Exception:
        logger.exception("get_item_returnability failed | oms_id=%s", oms_id, exc_info=True)
        return None


