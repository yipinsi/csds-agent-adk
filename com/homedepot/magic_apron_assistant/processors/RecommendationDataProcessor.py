import asyncio
import logging
from ast import literal_eval

import requests

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.constants.Constants import GRAPHQL_HEADERS
from com.homedepot.magic_apron_assistant.external_services.graphql.queries import RecsGraphqlQueries
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.RecsGraphqlQueries import TAXONOMY_DETAILS
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptLoader import PromptLoader
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptUtils import PromptUtils
from com.homedepot.magic_apron_assistant.generative_ai.agent_tools.QnaToolsUtils import qna_brain_agent
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
logger = logging.getLogger(__name__)

headers = GRAPHQL_HEADERS

class RecommendationDataProcessor:

    @staticmethod
    async def answer_product_project_generic(reform_question, user_question, oms_id, store_id, zip_code, product_taxonomy, description,
                                       product_label, model, model_name):
        system_prompt = await PromptLoader.custom_qna_prompt(oms_id, store_id, zip_code, product_taxonomy, description,
                                          product_label, model_name)
        answer = await qna_brain_agent(oms_id, store_id, zip_code, reform_question, user_question, system_prompt, model, model_name)
        return answer

    @staticmethod
    async def get_recommendation_flags(oms_id, store_id, store_zip):
        url = ConfigurationManagerUtils.get_service_url(service_name="productClientOnlyProduct")
        variables = {
            "itemId": oms_id,
            "storeId": store_id,
            "zipCode": store_zip
        }
        body = RecsGraphqlQueries.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY

        try:
            ### addFeatureSwitch product_client_only_product
            if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED) is False:
                logger.warning("Feature switch is disabled for productClientOnlyProduct")
                return None

            response = await AsyncHttpClient.fetch_data(url,
                                                        payload={"query": body, "variables": variables},
                                                        headers=Constants.GM_EXPERIENCE_HEADERS)
            json_data = response.json()

            if 'errors' in json_data:
                logger.error("Errors in response: %s", json_data['errors'])
                return None

            recommendation_flags = json_data['data']['product']['info']['recommendationFlags']
            # recommendation_flags = [key for key, value in recommendation_flags.items() if value]
            return recommendation_flags
        except Exception as e:
            logger.exception(f"Unexpected error making POST request to {url}: %s", e)
            return None



    @staticmethod
    async def call_api_by_recommendation_type(oms_id, store_id, store_zip, api_name):
        """
        Dynamically calls the recs API based on the api_type.

        Args:
            oms_id (str): OMS ID.
            store_id (str): Store ID.
            store_zip (str): Store ZIP code.
            api_name (str): The API type to call (e.g., irgaccessories, battery_collection).

        Returns:
            dict or None: API response.
        """
        return await RecommendationDataProcessor.call_recs_api(
            oms_id, store_id, store_zip, api_name=api_name, data_source=api_name
        )

    @staticmethod
    async def call_recs_api(oms_id, store_id, store_zip, api_name, data_source):
        url = ConfigurationManagerUtils.get_service_url(service_name="recs")
        variables = {
            "anchorId": oms_id,
            "apiName": api_name,
            "appId": "desktop",
            "dataSource": data_source,
            "maxResults": "18",
            "storeId": store_id,
            "zipCode": store_zip,
            "key": "magicapronkey",
            "skipInstallServices": False
        }
        body = RecsGraphqlQueries.RECS_QUERY

        try:
            ### addFeatureSwitch recs api
            if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.RECS_API_ENABLED) is False:
                logger.warning("Feature switch is disabled for recs api")
                return None
            response = await AsyncHttpClient.fetch_data(url,
                                                        payload={"query": body, "variables": variables},
                                                        headers=Constants.GM_EXPERIENCE_HEADERS)
            json_data = response.json()

            # Filter the products
            json_data["data"]["recs"]["products"] = [
                product for product in json_data["data"]["recs"]["products"]
                if product.get("product", {}).get("identifiers", {}).get("itemId") != oms_id
            ]

            if 'errors' in json_data:
                logger.info("Errors in response: %s", json_data['errors'])
                return None

            return json_data['data']['recs']
        except requests.exceptions.RequestException as e:
            logger.info(f"Error making POST request to {url}: {str(e)}")
            return None

    @staticmethod
    async def call_fbr_api(oms_id, store_id, store_zip):
        url = ConfigurationManagerUtils.get_service_url(service_name="fbr")
        variables = {
            "itemId": oms_id,
            "appId": "desktop",
            "storeId": store_id,
            "zipCode": store_zip
        }
        body = RecsGraphqlQueries.FBR_QUERY

        try:
            ### addFeatureSwitch fbr api
            if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.FBR_API_ENABLED) is False:
                logger.warning("Feature switch is disabled for fbr api")
                return None

            response = await AsyncHttpClient.fetch_data(url,
                                                        payload={"query": body, "variables": variables},
                                                        headers=Constants.GM_EXPERIENCE_HEADERS)
            json_data = response.json()

            # Remove the anchor product
            json_data["data"]["fbr"]["fbrItems"] = [
                item for item in json_data["data"]["fbr"]["fbrItems"]
                if item["product"]["identifiers"]["itemId"] != oms_id
            ]

            if 'errors' in json_data:
                logger.info("Errors in response: %s", json_data['errors'])
                return None

            return json_data['data']['fbr']
        except requests.exceptions.RequestException as e:
            logger.info(f"Error making POST request to {url}: {str(e)}")
            return None

    @staticmethod
    async def call_packages_api(oms_id, store_id, store_zip):
        url = ConfigurationManagerUtils.get_service_url(service_name="packages")
        variables = {
            "skipKPF": False,
            "skipSpecificationGroup": False,
            "itemId": oms_id,
            "limit": None,
            "storeId": store_id
        }
        body = RecsGraphqlQueries.PACKAGES_QUERY

        try:
            ### addFeatureSwitch packages api
            if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PACKAGES_API_ENABLED) is False:
                logger.warning("Feature switch is disabled for packages api")
                return None
            response = await AsyncHttpClient.fetch_data(url,
                                                        payload={"query": body, "variables": variables},
                                                        headers=Constants.GM_EXPERIENCE_HEADERS)
            json_data = response.json()

            # Remove the anchor item from each package's products list
            for package in json_data["data"]["packages"]:
                package["products"] = [
                    product for product in package["products"]
                    if product.get("identifiers", {}).get("itemId") != oms_id
                ]

            if 'errors' in json_data:
                logger.info("Errors in response: %s", json_data['errors'])
                return None

            return json_data['data']['packages']
        except requests.exceptions.RequestException as e:
            logger.info(f"Error making POST request to {url}: {str(e)}")
            return None

    @staticmethod
    async def get_product_taxonomy_details(item_id):
        """
        Fetches product taxonomy details, ensuring null values in the JSON response are handled gracefully.

        Args:
            item_id (str): The product's item ID.

        Returns:
            tuple: A tuple containing product_taxonomy (str), seo_description (str), and product_label (str).
                   Empty strings are returned for any null or missing values.
        """
        product_label = ""
        product_taxonomy = ""
        seo_description = ""
        try:

            ### addFeatureSwitch productClientOnlyProduct

            if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED) is False:
                logger.warning("Feature switch is disabled for productClientOnlyProduct")
                return "", "", ""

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

            # Extract productLabel
            product_label = DataFormatUtils.safe_get(response, ["data", "product", "identifiers", "productLabel"], default="")

            # Extract seoDescription
            seo_description = DataFormatUtils.safe_get(response, ["data", "product", "seoDescription"], default="")

            # Extract taxonomy breadcrumbs
            bread_crumbs = DataFormatUtils.safe_get(response, ["data", "product", "taxonomy", "breadCrumbs"], default=[])
            product_taxonomy = " > ".join(crumb.get("label", "") for crumb in bread_crumbs) if bread_crumbs else ""

        except Exception:
            # Handle exceptions by returning empty values
            logger.exception("Exception in get_product_taxonomy_details", exc_info=True)

        return product_taxonomy, seo_description, product_label


    @staticmethod
    async def post_recs_product_info_graphql(url, query, oms_ids):
        variables = {
            "itemIds": oms_ids,
        }

        try:
            response = await AsyncHttpClient.fetch_data(url=url,
                                                        payload={"query": query, "variables": variables},
                                                        headers=Constants.GRAPHQL_HEADERS)
            json_data = response.json()

            if 'errors' in json_data:
                logger.error(f"Errors in response:{json_data['errors']}", )
                return None

            products_data = json_data['final_output']['products']  # Access the list of products

            simplified_info = []

            for product in products_data:
                product_info = {
                    'item_id': product['identifiers'].get('itemId', 'N/A'),
                    'brandName': product['identifiers'].get('brandName', 'N/A'),
                    'productLabel': product['identifiers'].get('productLabel', 'N/A'),
                    'description': product['details'].get('description', 'N/A'),
                    'highlights': product['details'].get('highlights', []),
                    'features': [
                        f"{spec['specName']}: {spec['specValue']}"
                        for group in product['specificationGroup']
                        for spec in group.get('specifications', [])
                    ]
                }
                simplified_info.append(product_info)

            return simplified_info

        except requests.exceptions.RequestException as e:
            logger.error(f"Error in GraphQL API call: {str(e)}", exc_info=True)
            return None

    @staticmethod
    def recs_output(products):
        """
        Processes a list of products to extract and prepare relevant details.

        Args:
            products (list): A list of product dictionaries.

        Returns:
            list: A list of dictionaries containing prepared product details.
        """
        product_details = []

        for prod in products:
            try:
                # Validate that the product is a dictionary
                if not isinstance(prod, dict):
                    #logger.warning("Invalid product format: Expected a dictionary.")
                    continue

                product_info = prod.get('product', {})
                if not isinstance(product_info, dict):
                   # logger.warning("Invalid product_info format: Expected a dictionary.")
                    continue

                identifiers = product_info.get('identifiers', {})
                if not isinstance(identifiers, dict):
                    #logger.warning("Invalid identifiers format: Expected a dictionary.")
                    continue

                pricing = product_info.get('pricing', {})
                if not isinstance(pricing, dict):
                   # logger.warning("Invalid pricing format: Expected a dictionary.")
                    continue

                try:
                    reviews = product_info.get('reviews', None)
                    if reviews is None:
                        #logger.warning("Reviews field is null. Defaulting to an empty dictionary.")
                        reviews = {}  # Default to an empty dictionary if reviews is null
                    elif not isinstance(reviews, dict):
                        #logger.warning("Invalid reviews format: Expected a dictionary.")
                        reviews = {}  # Default to an empty dictionary if reviews is not a dictionary
                    else:
                        ratings_reviews = reviews.get('ratingsReviews', {})
                        if not isinstance(ratings_reviews, dict):
                           # logger.warning("Invalid ratingsReviews format: Expected a dictionary.")
                            reviews = {}
                        else:
                            reviews = ratings_reviews
                except Exception:
                    logger.exception("Error while extracting reviews from product_info", exc_info=True)
                    reviews = {}  # Default to an empty dictionary in case of an error

                images = product_info.get('media', {}).get('images', [])
                if not isinstance(images, list) or not images:
                    images = [{}]  # Default to an empty image dictionary

                image_info = images[0] if isinstance(images[0], dict) else {}

                # Extract and validate critical fields
                item_id = identifiers.get('itemId', None)
                if not item_id or not isinstance(item_id, str):
                    logger.warning("Missing or invalid itemId. Skipping product.")
                    continue

                # Validate price
                try:
                    price = float(pricing.get('original')) if pricing.get('original') is not None else None
                    if price is None or price <= 0:
                       # logger.warning(f"Missing or invalid price for itemId {item_id}. Skipping product.")
                        continue
                except (ValueError, TypeError):
                   # logger.warning(f"Price parsing failed for itemId {item_id}. Skipping product.")
                    continue

                # Extract and validate optional fields
                product_name = identifiers.get('productLabel', None)
                if product_name and not isinstance(product_name, str):
                   # logger.warning(f"Invalid product name format for itemId {item_id}.")
                    product_name = None

                brand_name = identifiers.get('brandName', None)
                if brand_name and not isinstance(brand_name, str):
                    logger.warning(f"Invalid brand name format for itemId {item_id}.")
                    brand_name = None

                # Validate average rating
                try:
                    average_rating = float(reviews.get('averageRating')) if reviews.get(
                        'averageRating') is not None else None
                    if average_rating is not None and (average_rating < 0 or average_rating > 5):
                       # logger.warning(f"Invalid average rating {average_rating} for itemId {item_id}. Setting to None.")
                        average_rating = None
                except (ValueError, TypeError):
                    logger.warning(f"Average rating parsing failed for itemId {item_id}. Setting to None.")
                    average_rating = None

                total_reviews =""
                try:
                    total_reviews = int(reviews.get('totalReviews')) if reviews.get(
                        'totalReviews') is not None else None
                except (ValueError, TypeError):
                    logger.warning(f"Average rating parsing failed for itemId {item_id}. Setting to None.")
                    average_rating = None

                # Validate and process image URL
                image_url = image_info.get('url', None)
                if image_url and isinstance(image_url, str):
                    image_url = image_url.replace('<SIZE>', '300')
                else:
                    #logger.warning(f"Invalid or missing image URL for itemId {item_id}.")
                    image_url = None  # Set to None if invalid or missing
                product_details.append({
                    'itemId': item_id,
                    'productName': product_name,
                    'brandName': brand_name,
                    "href": f"https://homedepot.com/p/{item_id}",
                    'imageUrl': image_url,
                    'price': price,
                    'averageRating': average_rating,
                    'totalReviews': total_reviews
                })

            except Exception:
                logger.exception("Error in recs_output while processing product", exc_info=True)
                continue

        return product_details

    @staticmethod
    async def get_active_containers(oms_id, store_id, store_zip):
        """
        Gets the active recommendation containers for the given product and store details.

        Args:
            oms_id (str): The product's OMS ID.
            store_id (str): The store ID.
            store_zip (str): The store's ZIP code.

        Returns:
            list: A list of active container names.
        """
        flag_to_ui = {
            "ACC": "You_Might_Also_Need",
            "batItems": "Battery_System_Experience",
            "collections": "More_From_This_Brand",
            "frequentlyBoughtTogether": "Frequently_Bought_Together",
            "pipCollections": "Make_It_Match",
            "visualNavigation": "More_Like_This",
            "pip_alternatives": "Customers_Also_Viewed",
            "ctl": "How_To_Style_It",
            "featureBasedRecommendations": "Compare_Similar_Products",
            "packages": "Bundles"
        }

        result = await RecommendationDataProcessor.get_recommendation_flags(oms_id, store_id, store_zip)
        result = [key for key, value in result.items() if value]
        result.append("pip_alternatives")
        active_container = [flag_to_ui.get(key, 'Key not found') for key in result]
        return active_container

    @staticmethod
    async def generate_system_prompt(model_name, oms_id, store_id, store_zip, product_taxonomy, description, product_label):
        """
        Generates the system prompt for the chatbot.

        Args:
            model_name (str): The name of the LLM model.
            oms_id (str): The product's OMS ID.
            store_id (str): The store ID.
            store_zip (str): The store's ZIP code.
            product_taxonomy (dict): The product taxonomy dictionary.
            description (str): The product description.
            product_label (str): The product label.

        Returns:
            str: The generated system prompt.
        """
        custom_chatbot_prefix = await PromptLoader.get_prompt("CUSTOM_CHATBOT_PREFIX", model_name)
        custom_recommendation_prompt = await PromptLoader.get_prompt("CUSTOM_RECOMMENDATIONS_PROMPT", model_name)

        return (custom_chatbot_prefix + f"""
          # Anchor Product Information:
          This is the information from the anchor product the user is currently looking at:
          * **PRODUCT ID:** {oms_id}
          * **STORE ID:** {store_id}
          * **ZIP CODE:** {store_zip}
          * **PRODUCT NAME:** {product_label}
          * **TAXONOMY:** {product_taxonomy}
          * **PRODUCT DESCRIPTION:** {description}

          Use anchor product information before recommending the container
          """ + custom_recommendation_prompt)

    @staticmethod
    @TracingUtils.traced_process("app.recs_data_processor.get_llm_recommendations")
    async def get_llm_recommendations(system_prompt, question, active_container, model):
        """
        Gets the recommendations from the LLM based on the active containers.

        Args:
            system_prompt (str): The system prompt for the chatbot.
            question (str): The user's user_question or query.
            active_container (list): The list of active container names.
            model (str): The model to use.

        Returns:
            list: A list of recommended container names.
        """
        api_to_ui = {
            "irgaccessories": "You_Might_Also_Need",
            "battery_collection": "Battery_System_Experience",
            "irgcollection": "More_From_This_Brand",
            "fbt_test": "Frequently_Bought_Together",
            "pipcollection": "Make_It_Match",
            "visuallysimilar_1_0": "More_Like_This",
            "pip_alternatives": "Customers_Also_Viewed",
            "ctl": "How_To_Style_It",
            "fbr": "Compare_Similar_Products",
            "packages": "Bundles"
        }

        prompt_template = system_prompt
        active_container = [key for key, value in api_to_ui.items() if value in active_container]
        prompt_input = {"active_modules_api_name": active_container, "Question": question}
        response = await PromptUtils.process_prompt_with_model(model, prompt_input, prompt_template)
        response = response.replace("json", "").replace("```", "")
        response = literal_eval(response)
        active_container = response[:3]
        return active_container

    @staticmethod
    async def recommend_product(question, oms_id, store_id, store_zip, product_taxonomy,
                          description, product_label, model_name, model):
        """
        Recommends products based on the provided user_question and product details.

        Args:
            question (str): The user's user_question or query.
            oms_id (str): The product's OMS ID.
            store_id (str): The store ID.
            store_zip (str): The store's ZIP code.
            product_taxonomy (str): The product taxonomy.
            description (str): The product description.
            product_label (str): The product label.
            model_name (str): The name of the LLM model.
            model(obj): The LLM model.

        Returns:
            list: A list of dictionaries containing recommended product details.
        """

        active_container = await RecommendationDataProcessor.get_active_containers(oms_id, store_id, store_zip)
        system_prompt = await RecommendationDataProcessor.generate_system_prompt(model_name, oms_id, store_id, store_zip, product_taxonomy,
                                                                     description, product_label)
        llm_suggested_containers = await RecommendationDataProcessor.get_llm_recommendations(system_prompt, question,
                                                                                active_container, model)
        display_info = await RecommendationDataProcessor. prepare_recs_display_info(llm_suggested_containers, oms_id, store_id, store_zip)

        return display_info

    @staticmethod
    async def prepare_recs_display_info(active_container, oms_id, store_id, store_zip):
        """
        Prepares the display information for the recommended products in parallel.

        Args:
            active_container (list): The list of active container names.
            oms_id (str): The product's OMS ID.
            store_id (str): The store ID.
            store_zip (str): The store's ZIP code.

        Returns:
            list: A list of dictionaries containing recommended product details.
        """
        api_to_ui = {
            "irgaccessories": "You_Might_Also_Need",
            "battery_collection": "Battery_System_Experience",
            "irgcollection": "More_From_This_Brand",
            "fbt_test": "Frequently_Bought_Together",
            "pipcollection": "Make_It_Match",
            "visuallysimilar_1_0": "More_Like_This",
            "pip_alternatives": "Customers_Also_Viewed",
            "ctl": "How_To_Style_It",
            "fbr": "Compare_Similar_Products",
            "packages": "Bundles"
        }


        async def process_api(api_name):
            """Helper function to process a single API."""
            temp_recs = {}
            try:
                if api_name == 'fbr':
                    result = await RecommendationDataProcessor.call_fbr_api(oms_id, store_id, store_zip)
                    if result:
                        result = RecommendationDataProcessor.recs_output(result['fbrItems'])
                    else:
                        result = []
                    temp_recs["tab_name"] = "Compare Similar Products"
                else:
                    result = await RecommendationDataProcessor.call_recs_api(oms_id, store_id, store_zip, api_name,
                                                                       api_name)
                    if result:
                        result = RecommendationDataProcessor.recs_output(result['products'])
                    else:
                        result = []
                    tab_name = api_to_ui[api_name].replace("_", " ")
                    temp_recs["tab_name"] = tab_name

                temp_recs["tab_type"] = "Recommendations"
                temp_recs["tab_description"] = ""
                temp_recs["product_details"] = result
            except Exception:
                logger.exception(f"Error in recs_output while accessing api {api_name}", exc_info=True)
                temp_recs["tab_name"] = api_name
                temp_recs["tab_type"] = "Error"
                temp_recs["tab_description"] = f"Failed to retrieve recommendations for {api_name}"
                temp_recs["product_details"] = []

            return temp_recs

        # Run all API calls in parallel

        display_info = await asyncio.gather(*(process_api(api_name) for api_name in active_container), return_exceptions=True)
        # Handle exceptions
        display_info = [
            result if not isinstance(result, Exception)
            else {"tab_name": api_name, "tab_type": "Error",
                  "tab_description": f"Failed to retrieve recommendations for {api_name}",
                  "product_details": []}
            for api_name, result in zip(active_container, display_info)
        ]


        return display_info