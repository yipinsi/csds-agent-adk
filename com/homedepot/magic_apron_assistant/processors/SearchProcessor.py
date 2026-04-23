import asyncio
import concurrent.futures
import logging
import os
from ast import literal_eval

from langchain_core.tracers.langchain import wait_for_all_tracers

from com.homedepot.magic_apron_assistant.constants import ConfigOptions
from com.homedepot.magic_apron_assistant.constants.Constants import (
    LANGCHAIN_API_KEY,
    LANGCHAIN_TRACING_V2,
    LANGSMITH_TRACE,
)
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    TEMPERATURE,
    MAX_OUTPUT_TOKENS,
    TOP_P,
)
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.exceptions.external import (
    IntentClassificationFailure,
)
from com.homedepot.magic_apron_assistant.external_services.rest.search.IntentClassifierDetails import (
    IntentClassifierDetails,
)
from com.homedepot.magic_apron_assistant.external_services.rest.search.SearchRetrievalDetails import (
    SearchRetrievalDetails,
)
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.processors.GenericDetailsProcessor import (
    GenericDetailsProcessor,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import (
    ConfigurationManagerUtils,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import (
    RehubConfigOrchestrator,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import (
    RequestContext,
)
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import (
    ExceptionHandlingUtils,
)
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainUtils import (
    LangChainUtils,
)
from com.homedepot.magic_apron_assistant.utils.genai_utils.ModelLoaderUtils import (
    ModelLoaderUtils,
)
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptLoader import (
    PromptLoader,
)
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptUtils import (
    PromptUtils,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import (
    AsyncUtilsTasks,
)

logger = logging.getLogger(__name__)


class SearchProcessor:
    @staticmethod
    @TracingUtils.traced_process("app.search_processor.search_details_retrieval")
    async def search_details_retrieval(
        oms_id, store_id, store_zip, reform_question, model_name, validated_input_data
    ):
        try:
            final_answer = {
                "generic": "",
                "search": {"search_summary": "", "plp_search_answer": ""},
                "intent": "",
            }

            intent_type = await IntentClassifierDetails.get_intent_classification(
                maa_request=validated_input_data, reform_question=reform_question
            )
            logger.info(
                f"intent_type ********* {intent_type} for question: {reform_question}"
            )

            # TODO remove after all stages are released
            # model_name_override = await RehubConfigOrchestrator.get_value_from_config_service(ConfigOptions.OVERRIDE_MODEL_NAME, model_name)
            model_name_override = RequestContext.get_effective_model_name()
            if RequestContext.get_model_override_name():
                logger.info(
                    f"{LangChainUtils.get_function_name(1)}|{RequestContext.get_request_id()}|Overriding model name from {model_name} to {model_name_override}"
                )
            model = ModelLoaderUtils.load_model(
                model_name_override, TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P
            )

            try:
                if not intent_type or not isinstance(intent_type, str):
                    logger.warning(
                        f"Intent classification returned None or invalid type for question: {reform_question}"
                    )
                    intent_type = "None"
                else:
                    intent_type = intent_type.strip()
                final_answer["intent"] = intent_type
            except Exception as e:
                raise IntentClassificationFailure(
                    f"Failed to parse intent_type for PLP Intent classification: {str(e)}"
                )
            if intent_type.lower() == "search":
                final_answer = await SearchProcessor.process_search_request(
                    model_name_override,
                    model,
                    reform_question,
                    store_id,
                    store_zip,
                    final_answer,
                )
            elif intent_type.lower() == "guide":
                final_answer["project"] = (
                    await GenericDetailsProcessor.get_project_guide_details(
                        model_name, reform_question
                    )
                )
            else:
                prompt_input = {
                    "Question": reform_question,
                }
                final_answer["generic"] = (
                    await GenericDetailsProcessor.get_generic_details(
                        model, model_name_override, prompt_input
                    )
                )
            return final_answer
        except MagicApronException as e:
            logger.exception(
                ExceptionHandlingUtils.format_traceback(
                    e, "Error in generate_search_details_response:"
                )
            )
            raise
        except Exception as e:
            logger.exception(
                ExceptionHandlingUtils.format_traceback(
                    e, "Error in generate_search_details_response:"
                )
            )
            return {}

    @staticmethod
    @TracingUtils.traced_process("app.search_processor.process_search_request")
    async def process_search_request(
        model_name, model, reform_question, store_id, store_zip, final_answer
    ):

        prompt_input = {"Question": reform_question}
        llm_response_data = await PromptUtils.process_prompt_with_model(
            model,
            prompt_input,
            await PromptLoader.get_prompt("HOME_PAGE_PROMPT", model_name),
        )

        try:
            llm_response_data = literal_eval(
                llm_response_data.replace("json", "").replace("```", "")
            )
        except Exception as e:
            logger.exception(f"Failed to parse search-term response data: {e}")
            llm_response_data = {}

        search_terms = llm_response_data.get("Search Term", [])
        plp_search_result = await SearchProcessor.run_searches_in_parallel(
            search_terms, "", store_id, store_zip
        )
        product_info = SearchProcessor.prepare_output(
            plp_search_result, llm_response_data
        )
        plp_summary = await SearchProcessor.summarize_from_product_desc(
            model_name, model, reform_question, product_info
        )

        product_info["products"] = [
            {k: v for k, v in x.items() if k != "search_term"}
            for x in product_info["products"]
        ]

        final_answer["search"]["plp_search_answer"] = product_info.get("products")
        final_answer["search"]["search_summary"] = plp_summary
        return final_answer

    @staticmethod
    async def run_searches_in_parallel(search_terms, filter_name, store_id, store_zip):
        """Run multiple search requests asynchronously using AsyncTaskUtils for task management."""

        async def fetch_search_details(search_term):
            """Fetch search details asynchronously."""
            try:
                return {
                    search_term: await SearchProcessor.get_plp_search_details(
                        search_term,
                        filter_name,
                        store_id,
                        store_zip,
                        1,  # Direct async call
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

        # ✅ Merge results into a single dictionary
        results = {}
        for result in search_results:
            if isinstance(result, dict):
                results.update(result)

        return results  # ✅ Returns a structured dictionary

    @staticmethod
    async def get_plp_search_details(
        question: str,
        filter_name: str,
        store_id: str,
        store_zip: str,
        semantic_product_retrieve: 1,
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
        plp_orc_result, plp_orc_type = (
            await SearchRetrievalDetails.retrieve_search_results(
                question, filter_name, store_id, store_zip
            )
        )

        if plp_orc_type == "skus":
            plp_orc_result = SearchProcessor.search_output(question, plp_orc_result)
        if plp_orc_type == "redirect":
            plp_orc_result = (
                await SearchRetrievalDetails.retrieve_semantic_search_results(
                    question, store_id, store_zip, semantic_product_retrieve
                )
            )
        return plp_orc_result

    @staticmethod
    def search_output(search_term, skus_data):
        """
        Processes SKU final_output to generate a search output with product details.

        Args:
            skus_data (list): A list of SKU dictionaries.

        Returns:
            dict: A dictionary containing the search output with product details.
        """
        try:

            # Use extract_product_details for each SKU in skus_data
            product_details = [
                SearchProcessor.extract_product_details(search_term, sku)
                for sku in skus_data[:4]
            ]

            # Construct the final result dictionary
            result = {"product_details": product_details}
            return result

        except Exception as e:
            logger.exception("Error in search_output %s", e, exc_info=True)
            return {}

    @staticmethod
    def extract_product_details(search_term, sku):
        """
        Extracts relevant product details from an SKU dictionary with comprehensive validations.

        Args:
            search_term (str): The search term used for the query.
            sku (dict): A dictionary containing SKU information.

        Returns:
            dict: A dictionary with extracted product details.
        """
        try:
            # Validate that the input is a dictionary
            if not isinstance(sku, dict):
                logger.warning("Invalid SKU format: Expected a dictionary.")
                return {}

            # Extract and validate the itemId
            item_id = sku.get("itemId")
            if not item_id or not isinstance(item_id, str):
                logger.warning("Missing or invalid itemId in SKU.")
                return {}

            # Extract product information
            info = sku.get("info", {})
            if not isinstance(info, dict):
                logger.warning(
                    f"Invalid 'info' format for itemId {item_id}. Expected a dictionary."
                )
                return {}

            description = info.get("productLabel", None)
            if description and not isinstance(description, str):
                logger.warning(
                    f"Invalid description format for itemId {item_id}. Setting to None."
                )
                description = None

            brand_name = info.get("brandName", None)
            if brand_name and not isinstance(brand_name, str):
                logger.warning(
                    f"Invalid brand name format for itemId {item_id}. Setting to None."
                )
                brand_name = None

            category = info.get("categoryHierarchy", None)
            if category and not isinstance(category, list):
                logger.warning(
                    f"Invalid categoryHierarchy format for itemId {item_id}. Setting to None."
                )
                category = None

            # Extract and validate pricing
            store_sku = sku.get("storeSku", {})
            if not isinstance(store_sku, dict):
                logger.warning(
                    f"Invalid 'storeSku' format for itemId {item_id}. Expected a dictionary."
                )
                store_sku = {}

            try:
                price = float(store_sku.get("pricing", {}).get("originalPrice", None))
                if price is None or price <= 0:
                    # logger.warning(f"Missing or invalid price for itemId {item_id}. Setting to None.")
                    price = None
            except (ValueError, TypeError):
                logger.warning(
                    f"Price parsing failed for itemId {item_id}. Setting to None."
                )
                price = None

            # Extract and validate ratings
            ratings_reviews = sku.get("ratingsReviews", {})
            if not isinstance(ratings_reviews, dict):
                logger.warning(
                    f"Invalid 'ratingsReviews' format for itemId {item_id}. Expected a dictionary."
                )
                ratings_reviews = {}

            try:
                average_rating = (
                    float(ratings_reviews.get("averageRating"))
                    if ratings_reviews.get("averageRating") is not None
                    else None
                )
                if average_rating is not None and (
                    average_rating < 0 or average_rating > 5
                ):
                    logger.warning(
                        f"Invalid average rating {average_rating} for itemId {item_id}. Setting to None."
                    )
                    average_rating = None
            except (ValueError, TypeError):
                logger.warning(
                    f"Average rating parsing failed for itemId {item_id}. Setting to None."
                )
                average_rating = None

            try:
                total_reviews = (
                    float(ratings_reviews.get("totalReviews"))
                    if ratings_reviews.get("totalReviews") is not None
                    else None
                )
            except (ValueError, TypeError):
                logger.warning(
                    f"total reviews parsing failed for itemId {item_id}. Setting to None."
                )
                total_reviews = None

            # Extract and validate image URL
            image_url = info.get("imageUrl", None)
            if image_url and isinstance(image_url, str):
                image_url = image_url.replace("<SIZE>", "300")
            else:
                logger.warning(f"Invalid or missing image URL for itemId {item_id}.")
                image_url = None

            # Construct and return the response dictionary
            response = {
                "itemId": item_id,
                "description": description,
                "category": category,
                "brandName": brand_name,
                "href": f"https://www.homedepot.com/s/{search_term.replace(' ', '%20')}",
                "imageUrl": image_url,
                "price": price,
                "averageRating": average_rating,
                "totalReviews": total_reviews,
            }
            return response

        except Exception as e:
            logger.exception("Error in extract_product_details %s", e, exc_info=True)
            return {}

    @staticmethod
    @TracingUtils.traced_process("app.search_processor.summarize_from_product_desc")
    async def summarize_from_product_desc(
        model_name, model, reform_question, product_info
    ):
        """
        Summarizes product descriptions using the LLM, based on the product search results.

        Args:
            model_name (str): The name of the model.
            model: The loaded LLM model.
            reform_question (str): The customer's user_question in reformulated form.
            product_info (dict): A dictionary containing product information from search results.

        Returns:
            str: A summary generated from the product descriptions.
        """
        # Create the validators for model from the given product descriptions
        search_terms_with_description = SearchProcessor.format_descriptions(
            {"plp_search_answer": product_info.get("products")}
        )
        prompt_input = {
            "Question": reform_question,
            "Description": search_terms_with_description,
        }
        plp_desc_result = await PromptUtils.process_prompt_with_model(
            model=model,
            prompt_input=prompt_input,
            prompt_template=await PromptLoader.get_prompt(
                "HOME_SEARCH_DESCRIPTION", model_name
            ),
        )
        plp_desc_result = plp_desc_result.replace("json", "").replace("```", "")
        return plp_desc_result

    @staticmethod
    def format_descriptions(data):
        return "\n".join(
            [
                f"'{item['search_term']}': {item['description']}"
                for item in data["plp_search_answer"]
            ]
        )

    @staticmethod
    def prepare_output(plp_search_result, llm_response_data):
        final_output = {"summary_desc": "", "products": []}
        search_terms = llm_response_data.get("Search Term", [])
        descriptions = llm_response_data.get("Description", {})

        for search_term in search_terms:
            plp_search_term = plp_search_result.get(search_term)
            if not plp_search_term:
                continue
            product_details = plp_search_result.get(search_term, {}).get(
                "product_details", []
            )
            if not product_details:
                continue  # Skip if no product details are available
            top_product = product_details[0]
            product = {
                "search_term": search_term,
                "itemId": top_product.get("itemId", ""),
                "description": descriptions.get(search_term, ""),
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
