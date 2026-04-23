import ast
import re
import json
import logging
import urllib

from collections import OrderedDict
from typing import Dict, Any, Tuple
from ast import literal_eval
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    NUM_VERSION
)
from com.homedepot.magic_apron_assistant.constants.Constants import SUMMARIZED, REFORMULATED, INTENT_SEARCH_REC
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.messages import ToolMessage
from com.homedepot.magic_apron_assistant.utils.database_utils.BigTableUtils import BigTableUtils
from com.homedepot.magic_apron_assistant.constants.Constants import WORK_FLOW_TYPE, AGENT_TYPE, AGENT_VERSION

logger = logging.getLogger(__name__)


class DataFormatUtils:

    @staticmethod
    def format_qna_data(qna_response):
        """
        Extracts questions and answers.

        Args:
        qna_result (dict): The QNA response.

        Returns:
        dict: A dictionary containing questions and corresponding answers.
        """

        # Dictionary to store questions and their answers
        question_dict = {}
        try:
            if isinstance(qna_response, str):
                qna_response = literal_eval(qna_response)
            # Iterate through each Q&A response in the result list
            qna_response_data = qna_response.get('data').get('questionsAnswers')

            # Iterate through each user_question-answer pair in the response
            for question_data in qna_response_data['Results']:
                try:
                    question_summary = question_data['QuestionSummary']
                    answer_ids = question_data['AnswerIds']
                    answers = []

                    # Find and collect corresponding answers for each answer ID
                    for answer_data in qna_response_data['Includes']['Answers']:
                        if answer_data['AnswerId'] in answer_ids:
                            answers.append(answer_data['Answer']['AnswerText'])

                    # Create a dictionary entry for each user_question, mapping it to its answers
                    question_dict[question_summary] = answers

                except Exception:
                    # Print and continue in case of any errors
                    logger.info(
                        "Exception in iterating qna_response_data in format_qna_data function in DataFormatUtils : ",
                        exc_info=True)
                    continue

            return question_dict

        except Exception:
            logger.info(
                "Exception in iterating  in format_qna_data function in DataFormatUtils : ", exc_info=True)

    @staticmethod
    def extract_recommendations(answer):
        pattern = re.compile(r"\(%<(\d+)>%\)")
        oms_ids = pattern.findall(answer)

        answer_modified = answer
        placeholder_oms_id_mapping = {}
        for idx, oms_id in enumerate(oms_ids):
            placeholder = f"oms_id_{idx}"
            answer_modified = answer_modified.replace(f"(%<{oms_id}>%)", f"{{{placeholder}}}")
            placeholder_oms_id_mapping[placeholder] = oms_id

        return answer_modified, placeholder_oms_id_mapping

    @staticmethod
    def transform_products_for_llm(data):
        try:
            # Handle None input
            if data is None:
                logger.info("Skipping: data is None")
                return {}

            # Handle invalid JSON error object
            if isinstance(data, dict) and data.get("error") == "invalid_json":
                logger.info(f"Skipping invalid JSON: {data.get('text', '')}")
                return {}

            output = {}

            for section_key, section_value in data.items():
                if not section_value:
                    continue

                products_list = []

                if section_key == 'packages' and isinstance(section_value, list):
                    # Special handling for packages: list of packages
                    for package in section_value:
                        if isinstance(package, dict):  # Safety check
                            try:
                                package_products = package.get('products', [])
                                for item in package_products:
                                    products_list.append(DataFormatUtils.extract_product(item))
                            except Exception as e:
                                logger.error(f"Error extracting package product in {section_key}: {e}")
                else:
                    # Normal sections
                    if isinstance(section_value, dict):
                        # Skip invalid JSON if nested here
                        if section_value.get("error") == "invalid_json":
                            logger.error(f"Skipping invalid JSON in {section_key}: {section_value.get('text', '')}")
                            continue
                        try:
                            products = section_value.get('products', [])
                            for item in products:
                                product = item.get('product', item)
                                products_list.append(DataFormatUtils.extract_product(product))
                        except Exception as e:
                            logger.error(f"Error extracting product in {section_key}: {e}")

                if products_list:
                    output[section_key] = products_list

            return output

        except Exception as e:
            logger.error(f"Unexpected error in transform_products_for_llm: {e}")
            return {}

    @staticmethod
    def extract_product(product):
        identifiers = product.get('identifiers', {})
        pricing = product.get('pricing', {})
        reviews = product.get('reviews', {}).get('ratingsReviews', {})
        media_list = product.get('media', {}).get('images', [])

        item_id = identifiers.get('itemId')
        product_label = identifiers.get('productLabel')
        brand_name = identifiers.get('brandName')

        price = pricing.get('value') or pricing.get('original')
        if isinstance(price, str):
            try:
                price = float(price.replace('$', '').strip())
            except Exception:
                price = None

        average_rating = reviews.get('averageRating')
        try:
            average_rating = float(average_rating) if average_rating is not None else None
        except Exception:
            average_rating = None

        total_reviews = reviews.get('totalReviews')
        try:
            total_reviews = int(total_reviews) if total_reviews is not None else None
        except Exception:
            total_reviews = None

        # image_url = None
        # if media_list:
        #     image_url = media_list[0].get('url')
        #     if image_url:
        #         image_url = image_url.replace('<SIZE>', '400')

        return {
            'id': item_id,
            'product': product_label,
            'brand': brand_name,
            'price': price,
            'rating': average_rating,
            'reviews': total_reviews,
            # 'image': image_url
        }

    @staticmethod
    def postprocess_recommendation_to_doc(result):
        try:
            # Initialize the document content with an empty string
            document_content = ""

            # Process each recommendation type
            for recommendation_type, recommendations in result.items():
                if recommendations:
                    # Add the recommendation type as a heading
                    document_content += f"<{recommendation_type}>\n"

                    # Add the JSON representation of the recommendations
                    document_content += json.dumps(recommendations, indent=4)

                    # Add a closing tag for the recommendation type
                    document_content += f"\n</{recommendation_type}>\n\n"

            return document_content
        except Exception as e:
            return "no recommendations"

    @staticmethod
    def contains_latex(text, model_name):
        if model_name.strip() == 'gpt-4o' or model_name.strip() == 'demo-gpt-4o':
            # Look for common LaTeX patterns
            latex_patterns = [
                r'\\[a-zA-Z]+',  # LaTeX commands
                r'\$.*?\$',  # Inline math expressions
                r'\\begin\{.*?\}',  # Begin environment
                r'\\end\{.*?\}',  # End environment
                r'\\frac\{.*?\}\{.*?\}'  # Fraction commands
            ]
        else:
            latex_patterns = [
                r'\\[a-zA-Z]+',  # LaTeX commands
                # r'\$.*?\$',  # Inline math expressions
                r'\\begin\{.*?\}',  # Begin environment
                r'\\end\{.*?\}',  # End environment
                r'\\frac\{.*?\}\{.*?\}'  # Fraction commands
                r'%.*'  # LaTeX comments (everything after a %)
            ]

        for pattern in latex_patterns:
            if re.search(pattern, text):
                return True
        return False

    @staticmethod
    def safe_get(d, keys, default=None):
        for key in keys:
            if isinstance(d, dict):
                d = d.get(key)
            else:
                return default
        return d if d is not None else default

    @staticmethod
    def to_camel_case(text):
        """
        Converts text to camel case.
        Examples:  'Best Match', 'Compare Similar Products', 'Customers Also Viewed',
        Output: 'bestMatch', 'compareSimilarProducts', 'customersAlsoViewed'
        Args:
            text: input

        Returns:
            str: The text in camel case.
        """
        if text:
            return re.sub(r'(\s+)(\w)', lambda m: m.group(2).upper(), text.lower()).replace(' ', '')
        else:
            return text

    @staticmethod
    def format_recs_search_data(search_results, recs_results):

        # Function to format a single recommendation item
        def format_item(item):
            return (
                f"{item['productName']} (ID: {item['itemId']}, Price: ${item['price']}, "
                f"Rating: {item.get('averageRating', 'N/A')} "
                f"({item.get('totalReviews', 'N/A')} reviews))\n"
                f"Link: {item['href']}"
            )

        formatted_search = ""
        if not (isinstance(search_results, list) and len(search_results) == 0):
            formatted_search = "Search Results:\n"
            for result in search_results:
                formatted_search += (
                    f"Item ID: {result['itemId']}\n"
                    f"Description: {result['description']}\n"
                    f"Category: {', '.join(result['category'])}\n"
                    f"Brand: {result['brandName']}\n"
                    f"Link: {result['href']}\n"
                    f"Image: {result['imageUrl']}\n"
                    f"Price: ${result['price']}\n"
                    f"Rating: {result['averageRating']} ({int(result['totalReviews'])} reviews)\n"
                    f"{'-' * 10}\n"
                )

        formatted_recommendations = ""
        if not (isinstance(recs_results, dict) and len(recs_results) == 0):
            # Building the formatted string
            formatted_recommendations = "Recommendations:\n"
            for category, items in recs_results.items():
                formatted_recommendations += f"\n{category.replace('_', ' ').title()}:\n"
                formatted_recommendations += "\n".join([format_item(item) for item in items])
                formatted_recommendations += "\n"

        formatted_string = formatted_search + formatted_recommendations
        return formatted_string

    @staticmethod
    def extract_user_qna_data(data, session_id=None):
        user_question_dict = {}
        summary_answer_dict = {}
        related_content_dict = {}
        formatted_result = {}

        # Iterate over the data to find the session with the provided session_id
        for idx, session in enumerate(data['sessionId']):
            if session.get('value') == session_id:
                timestamp = session.get('timestamp')
                # Extracting the `userQuestion`, `summaryAnswer`, and `relatedContent` fields into dictionaries with `timestamp` as the key
                try:
                    if REFORMULATED and 'reformulatedUserQuestion' in data and data['reformulatedUserQuestion']:
                        user_question_dict[timestamp] = data['reformulatedUserQuestion'][idx]['value']
                    else:
                        user_question_dict[timestamp] = data['userQuestion'][idx]['value']

                    if SUMMARIZED and 'summarizedAnswers' in data and data['summarizedAnswers']:
                        summary_answer_dict[timestamp] = data['summarizedAnswers'][idx]['value']
                    else:
                        summary_answer_dict[timestamp] = data['summaryAnswer'][idx]['value']
                        related_content_dict[timestamp] = data.get('relatedContent', [])[idx]['value']
                        for key, value in related_content_dict.items():
                            search_recs_result = value.replace('null', 'None')
                            if search_recs_result:
                                try:
                                    search_recs_result = ast.literal_eval(search_recs_result)
                                except Exception:
                                    search_recs_result = {}

                            # Build the formatted string
                            search_results = search_recs_result.get("relatedSearchResults", [])
                            recs_results = search_recs_result.get("recommendations", {})
                            formatted_result[key] = DataFormatUtils.format_recs_search_data(search_results, recs_results)
                except Exception as e:
                    ## if adding the new column try and catch need to added for index out of range error
                    user_question_dict[timestamp] = ""
                    summary_answer_dict[timestamp] = ""
        # Merge the dictionaries based on the `timestamp` key
        merged_dict = {}
        for key in user_question_dict.keys():
            if key in summary_answer_dict:
                merged_dict[key] = {
                    'question': user_question_dict[key],
                    'answer': summary_answer_dict[key] + formatted_result.get(key, '')
                }

        # Extract the `value` fields from the merged dictionary into lists of `questions` and `answers`
        questions = [item['question'] for item in merged_dict.values()]
        answers = [item['answer'] for item in merged_dict.values()]

        final_answer = []
        # Display the questions and answers
        for i in range(len(questions)):
            final_answer.append({f"{questions[i]}": f"{answers[i]}"})

        return final_answer

    @staticmethod
    def llm_memory(data, session_id=None):
        if not data or (isinstance(data, dict) and not data.keys()):
            return None
        data = data['user_data']
        data = DataFormatUtils.extract_user_qna_data(data, session_id)
        chat_history = []
        for qna in data:
            question = list(qna.keys())[0]
            chat_history.append(("human", question))
            answer = list(qna.values())[0]
            chat_history.append(("ai", answer))

        chat_history = chat_history[:10]

        reversed_conversations = []
        for i in range(len(chat_history) - 1, -1, -2):
            reversed_conversations.append(chat_history[i - 1])  # Add 'human' entry
            reversed_conversations.append(chat_history[i])

        return reversed_conversations

    @staticmethod
    def parse_json_or_literal(val):
        if not isinstance(val, str):
            return val
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            try:
                return ast.literal_eval(val)
            except Exception as e:
                return val

    @staticmethod
    def get_convo_history(user_id):
        # Parsing JSON response
        try:
            response_data = BigTableUtils.get_data_by_userid(user_id, NUM_VERSION)
            return json.loads(response_data) if isinstance(response_data, str) else response_data or {}
        except Exception as e:
            response_data = {}
            logging.exception("Request failed returning empty response: %s", e, exc_info=True)
            return response_data

    @staticmethod
    def has_existing_session(user_id: str, session_id: str) -> bool:
        """
        Validates whether a user_id + session_id pair already exists in storage,
        distinguishing a new user (first interaction) from an existing / returning user.

        Delegates to BigTableUtils.check_existing_session which performs a lightweight
        read_row lookup against agent_interaction_details_table using the composite key
        '{user_id}#{session_id}'.

        Args:
            user_id (str): The user identifier (svocId or mcvisId).
            session_id (str): The session identifier from the request context.

        Returns:
            bool: True  → existing user / session found in BigTable (returning user).
                  False → no record found (new user / new session).
        """
        try:
            return BigTableUtils.check_existing_session(user_id, session_id)
        except Exception as e:
            logging.exception(
                "Exception in has_existing_session in DataFormatUtils for user_id=%s session_id=%s: %s",
                user_id, session_id, e, exc_info=True
            )
            return False

    @staticmethod
    def format_recs_search_result(search_results, recs_results):
        # Function to format a single recommendation item
        def format_item(item):
            return (
                f"{item['productName']} (ID: {item['itemId']}, Price: ${item['price']}, "
                f"Rating: {item.get('averageRating', 'N/A')} "
                f"({item.get('totalReviews', 'N/A')} reviews))\n"
                f"Link: {item['href']}"
            )

        formatted_search = ""
        if not (isinstance(search_results, list) and len(search_results) == 0):
            formatted_search = "Search Results:\n"
            for result in search_results:
                formatted_search += (
                    f"Item ID: {result['itemId']}\n"
                    f"Description: {result['description']}\n"
                    f"Category: {', '.join(result['category'])}\n"
                    f"Brand: {result['brandName']}\n"
                    f"Link: {result['href']}\n"
                    f"Image: {result['imageUrl']}\n"
                    f"Price: ${result['price']}\n"
                    f"Rating: {result['averageRating']} ({result['totalReviews']} reviews)\n"
                    f"{'-' * 10}\n"
                )

        formatted_recommendations = ""
        if not (isinstance(recs_results, dict) and len(recs_results) == 0):
            # Building the formatted string
            formatted_recommendations = "Recommendations:\n"
            for category, items in recs_results.items():
                formatted_recommendations += f"\n{category.replace('_', ' ').title()}:\n"
                formatted_recommendations += "\n".join([format_item(item) for item in items])
                formatted_recommendations += "\n"

        formatted_string = formatted_search + "\n" + formatted_recommendations
        return formatted_string

    @staticmethod
    async def get_formatted_output(data):
        # Extract search and recommendation results
        search_results = data.get('relatedContent', {}).get('relatedSearchResults', [])

        recommendation_results = {}  # Empty dictionary for now, as no recs provided

        # Call the function and print formatted string
        formatted_answer = data.get('responseSummary', {}).get('summaryAnswer', "") + "\n" + DataFormatUtils.format_recs_search_result(
            search_results,
            recommendation_results)

        return formatted_answer

    @staticmethod
    def construct_final_response(answer, validated_input_data, model_name):
        """
        Prepares the default final output JSON for Magic Apron Assistant.

        Args:
            answer (str): The bot's response text.
            validated_input_data (MagicApronAssistantInput): The Pydantic-validated input.
            model_name (str): The name of the model used for response generation.

        Returns:
            dict: The final output JSON adhering to the expected schema.
        """
        final_output = {}
        try:
            # Extract user context
            user_context = {
                "userIdentities": {
                    "mcvisId": validated_input_data.userContext.userIdentities.mcvisId,
                    "svocId": validated_input_data.userContext.userIdentities.svocId,
                },
                "sessionId": validated_input_data.userContext.sessionId,
                "requestId": RequestContext.get_request_id(),
                "storeId": validated_input_data.userContext.storeId,
                "zipCode": validated_input_data.userContext.zipCode,
                "deviceType": validated_input_data.userContext.deviceType,
                "language": validated_input_data.userContext.language,
            }

            # Extract page context
            page_context = {
                "pageType": validated_input_data.pageContext.pageType,
                "referrerPage": validated_input_data.pageContext.referrerPage,
                "timestamp": validated_input_data.pageContext.timestamp.isoformat(),
            }

            # Initialize default response components
            response_summary = {"userQuestion": "", "summaryAnswer": ""}
            related_content = {"relatedSearchResults": []}
            suggested_questions = []
            follow_up_questions = []

            if validated_input_data.questionContext.userQuestion:
                user_question = validated_input_data.questionContext.userQuestion
                response_summary = {
                    "userQuestion": user_question,
                    "summaryAnswer": answer
                }

            # Construct the final output JSON
            final_output = OrderedDict({
                "userContext": user_context,
                "pageContext": page_context,
                "responseSummary": response_summary,
                "relatedContent": related_content,
                "suggestedQuestions": suggested_questions,
                "followUpQuestions": follow_up_questions,
            })

        except Exception as e:
            logger.exception("Error in construct_final_response: %s", str(e), exc_info=True)
        finally:
            return final_output
        
    @staticmethod
    async def construct_paint_response(
        answer: str,
        validated_input_data,
        model_name: str,
        paint_context: dict,
        session_state: dict = None,
    ) -> Tuple[dict, list]:
        """
        Prepares the final output JSON for paint agent responses.

        Args:
            answer (str): The bot's response text.
            validated_input_data (MagicApronAssistantInput): The Pydantic-validated input.
            model_name (str): The name of the model used for response generation.
            paint_context (dict): The paint context from session state (_paint_context_output).
            session_state (dict): The session state for generating suggested questions.

        Returns:
            dict: The final output JSON with paint context.
        """
        from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantOutput import MagicApronAssistantOutput
        from com.homedepot.magic_apron_assistant.agents.common.tools.GenerateQuestions import generate_paint_suggested_questions

        # Generate suggested questions for paint if enabled
        suggested_questions = []
        suggested_metadata = {}
        
        if validated_input_data.suggestedQuestions:
            try:
                # Extract user question and agent response for dynamic question generation
                user_question = validated_input_data.questionContext.userQuestion if validated_input_data.questionContext else None
                suggested_questions, suggested_metadata = await generate_paint_suggested_questions(
                    paint_context=paint_context,
                    session_state=session_state or {},
                    model_name=model_name,
                    user_question=user_question,
                    last_agent_response=answer[:500] if answer else None  # Truncate for prompt size
                )
                logger.info(f"[DataFormatUtils] Generated {len(suggested_questions)} paint suggested questions")
            except Exception as e:
                logger.warning(f"[DataFormatUtils] Failed to generate paint suggested questions: {e}")

        # Build complete paint response using Pydantic model
        response_model = MagicApronAssistantOutput.from_validated_input(
            validated_input_data=validated_input_data,
            summary_answer=answer,
            request_id=RequestContext.get_request_id(),
            suggested_questions=suggested_questions,
            suggested_metadata=suggested_metadata,
            paint_context=paint_context,
        )

        intent = session_state.get('intent', []) if session_state else []
        
        return response_model.model_dump(exclude_none=True), intent
 
    @staticmethod
    async def construct_final_response_adk(
        results: str,
        validated_input_data,
        session_state: Dict[str, Any],
        model_name: str,
        suggested_questions: list = None,
        suggested_metadata: dict = None
    ) -> Tuple[Dict[str, Any], list]:
        """
        ADK-compatible version: Constructs final response exactly like old ProductAgent.
        Extracts product IDs from markdown table in agent's final answer and calls ground_product_ids.
        
        Args:
            results: The final text answer from the agent (contains markdown table)
            validated_input_data: Pydantic-validated input data
            session_state: Session state (used to check if product_search_tool was invoked)
            model_name: Model name for metadata
            suggested_questions: List of suggested questions (optional)
            suggested_metadata: Metadata for suggested questions (optional)
            
        Returns:
            Final output dictionary matching MAA schema
        """
        from com.homedepot.magic_apron_assistant.agents.product_agent.utils.PrepareProductCatalogUtils import (
            ground_product_ids_from_markdown
        )
        from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
        from collections import OrderedDict
        import re
        
        final_output = {}
        try:

            intent = session_state.get('intent', [])
            # Extract user context
            user_context = {
                "userIdentities": {
                    "mcvisId": validated_input_data.userContext.userIdentities.mcvisId,
                    "svocId": validated_input_data.userContext.userIdentities.svocId,
                },
                "sessionId": validated_input_data.userContext.sessionId,
                "requestId": RequestContext.get_request_id(),
                "storeId": validated_input_data.userContext.storeId,
                "zipCode": validated_input_data.userContext.zipCode,
                "deviceType": validated_input_data.userContext.deviceType,
                "language": validated_input_data.userContext.language,
            }

            # Extract page context
            page_context = {
                "pageType": validated_input_data.pageContext.pageType,
                "referrerPage": validated_input_data.pageContext.referrerPage,
                "timestamp": validated_input_data.pageContext.timestamp.isoformat(),
            }

            # Extract markdown table from product search results BEFORE cleaning (for product grounding)
            extracted_markdown_table = DataFormatUtils._extract_markdown_table_from_text(results)

            # Remove HTML table from results for cleaner response
            clean_results = DataFormatUtils._remove_html_table_from_text(results)

            # Response summary
            response_summary = {
                "userQuestion": validated_input_data.questionContext.userQuestion,
                "summaryAnswer": clean_results
            }

            # Related content - initialize with empty recommendations
            related_content = {"relatedSearchResults": [], "recommendations": {}}
            
            # Use extracted markdown table from results if available,
            # otherwise fall back to session state search_results
            search_results_md = extracted_markdown_table or session_state.get('search_results', '')
            
            if search_results_md:
                try:
                    # Extract store context
                    store_id = str(validated_input_data.userContext.storeId) if validated_input_data.userContext else "121"
                    store_zip = str(validated_input_data.userContext.zipCode) if validated_input_data.userContext else "30339"
                    
                    # Call ground_product_ids_from_markdown (mimics old behavior)
                    tool_response = await ground_product_ids_from_markdown(
                        search_results_md,
                        store_id,
                        store_zip
                    )
                    
                    # Extract products from response (same structure as old ProductAgent)
                    products = tool_response.get(INTENT_SEARCH_REC, {}).get("plp_search_answer", [])
                    
                    if products:
                        # Limit to top 7 products
                        related_content["recommendations"]["bestMatch"] = products[:7]
                        logger.info(f"[construct_final_response_adk] Added {len(products[:7])} products to bestMatch")
                    else:
                        logger.warning(f"[construct_final_response_adk] No products returned from ground_product_ids_from_markdown")
                        
                except Exception as e:
                    # Log error but continue with empty recommendations
                    logger.error(
                        f"[construct_final_response_adk] Error processing search results: {e}",
                        exc_info=True
                    )
                    # Keep related_content as initialized (empty recommendations)

            # Suggested questions - empty for now
            suggested_questions = suggested_questions or []
            suggested_metadata = suggested_metadata or {}

            # Follow-up questions - empty
            follow_up_questions = []

            # Clarifying questions - empty
            clarifying_questions = []

            final_output = OrderedDict({
                "userContext": user_context,
                "pageContext": page_context,
                "responseSummary": response_summary,
                "relatedContent": related_content,
                "suggestedQuestions": suggested_questions,
                "suggestedQuestionsMetadata": suggested_metadata,
                "followUpQuestions": follow_up_questions,
                "clarifyingQuestions": clarifying_questions
            })

        except Exception as e:
            logger.exception(
                "[construct_final_response_adk] Exception: %s",
                e,
                exc_info=True
            )
            raise

        return final_output, intent

    @staticmethod
    def _remove_html_table_from_text(text: str) -> str:
        """
        Removes HTML table from text, preserving surrounding content with newlines.
        
        Args:
            text: Text potentially containing HTML table
            
        Returns:
            str: Text with HTML table removed
        """
        if not text:
            return ""
        
        # Remove HTML table but keep surrounding text
        html_table_pattern = r'<table>.*?</table>'
        cleaned_text = re.sub(html_table_pattern, '', text, flags=re.DOTALL | re.IGNORECASE)
        
        # Clean up excessive newlines (more than 2 consecutive)
        cleaned_text = re.sub(r'\n{3,}', '\n\n', cleaned_text)
        
        return cleaned_text.strip()

    @staticmethod
    def _extract_markdown_table_from_text(text: str) -> str:
        """
        Extracts the first markdown or HTML table found in the given text.
        Converts HTML tables to markdown format for processing.
        
        Args:
            text: Text containing markdown or HTML table(s)
            
        Returns:
            str: The extracted table in markdown format, or empty string if none found
        """
        if not text:
            return ""
        
        # First, try to extract HTML table and convert to markdown
        html_table_pattern = r'<table>(.*?)</table>'
        html_match = re.search(html_table_pattern, text, re.DOTALL | re.IGNORECASE)
        
        if html_match:
            html_table = html_match.group(0)
            
            # Parse HTML table rows
            rows = []
            row_pattern = r'<tr>(.*?)</tr>'
            for row_match in re.finditer(row_pattern, html_table, re.DOTALL | re.IGNORECASE):
                row_content = row_match.group(1)
                
                # Extract cells (td or th)
                cell_pattern = r'<t[dh]>(.*?)</t[dh]>'
                cells = [cell_match.group(1).strip() for cell_match in re.finditer(cell_pattern, row_content, re.IGNORECASE)]
                
                if cells:
                    rows.append(cells)
            
            if rows:
                # Convert to markdown format
                markdown_lines = []
                
                # Create header — first column is always product_id
                if len(rows[0]) == 2:
                    markdown_lines.append("| product_id | productName |")
                    markdown_lines.append("| --- | --- |")
                elif len(rows[0]) == 3:
                    markdown_lines.append("| product_id | productName | description |")
                    markdown_lines.append("| --- | --- | --- |")
                else:
                    # Fallback: first column is always product_id
                    headers = ["product_id"] + [f"col_{i}" for i in range(1, len(rows[0]))]
                    markdown_lines.append("| " + " | ".join(headers) + " |")
                    markdown_lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
                
                # Add data rows
                for row in rows:
                    markdown_lines.append("| " + " | ".join(row) + " |")
                
                return "\n".join(markdown_lines)
        
        # Otherwise, try to extract markdown table (original logic)
        lines = text.split('\n')
        table_lines = []
        in_table = False
        
        for line in lines:
            stripped = line.strip()
            
            # Check if line looks like a markdown table row (contains |)
            if '|' in stripped:
                if not in_table:
                    in_table = True
                table_lines.append(line)
            else:
                # If we were in a table and hit a non-table line, we're done
                if in_table:
                    break
        
        if table_lines:
            return '\n'.join(table_lines)
        
        return ""

    """
    Function to extract search term from the 'href' attribute
    Common URL Decoding Character Sequences
        %20 → " " (space)
        %3A → ":" (colon)
        %2F → "/" (slash)
        %3F → "?" (question mark)
        %3D → "=" (equal sign)
    """
    @staticmethod
    def extract_search_term(href):
        """
        Extracts the search term from the given URL.
        Args:
            href:

        Returns:
            str: The extracted search term.

        """
        try:
            if href:
                # Handle URLs with "search" or "s" in them
                if "/s/" in href:

                    search_part = href.split("/s/", 1)[1]

                    # Remove any query parameters
                    if "?" in search_part:
                        search_part = search_part.split("?", 1)[0]

                    # Decode the search term
                    return urllib.parse.unquote(search_part)

                # Handle URLs with "p" in them
                elif "/p/" in href:
                    # Extract the product path
                    product_path = href.split("/p/", 1)[1]

                    # For product URLs, we need the path components except the last one (SKU)
                    if product_path.count("/") >= 1:
                        # Split by slashes and get all parts except the last one (usually the SKU/ID)
                        parts = product_path.split("/")
                        product_name = "/".join(parts[:-1])
                        return urllib.parse.unquote(product_name)
                    else:
                        # If no additional slashes, return the whole path
                        return urllib.parse.unquote(product_path)

        except Exception as e:
            logger.error(f"Error extracting search term from URL:{href} | {str(e)}")
        return None


    # Function to extract fulfillment details and include in-store location only for BOPIS
    @staticmethod
    async def extract_fulfillment_details(instore_location_data, fulfillment_options):
        try:

            available_fulfillment_services = {
                "pickup_services": [],
                "delivery_services": []
            }

            predefined_services = {
                "bopis": "Available for both in-store pickup and online order with in-store pickup",
                "boss": "Item must be ordered online before store pickup",
                "sth": "Standard Home Delivery",
                "bodfs": "Buy Online Deliver From Store",
                "express delivery": "Express Delivery"
            }

            unavailable_services = set(predefined_services.keys())

            if fulfillment_options == []:
                return {"available_fulfillment_services": None}

            for option in fulfillment_options:
                for service in option.get("services", []):
                    service_type = service.get("type")

                    if service_type in unavailable_services:
                        unavailable_services.remove(service_type)

                    service_details = {
                        "fulfillment_type": predefined_services.get(service_type, service_type),
                        "delivery_dates": service.get("deliveryDates"),
                        "delivery_timeline": service.get("deliveryTimeline"),
                        "free_shipping": service.get("hasFreeShipping", False),
                        "delivery_charge": service.get("deliveryCharge")
                    }

                    # Extract store details only for pickup services
                    if service_type in ["bopis","boss"]:
                        service_details["store_details"] = []

                        for store in service.get("locations", []):
                            inventory_data = store.get("inventory", {}).get("quantity", 0)
                            if inventory_data == 0:
                                continue
                            store_id = store.get("locationId")
                            store_info = {
                                "store_name": store.get("storeName"),
                                "state": store.get("state"),
                                "is_in_stock": store.get("inventory", {}).get("isInStock", False),
                                "available_quantity": store.get("inventory", {}).get("quantity", 0),
                                "curbside_pickup": store.get("curbsidePickupFlag", False),
                                "distance": store.get("distance", False)
                            }

                            # Add in-store product location only for BOPIS
                            if service_type == "bopis" and instore_location_data is not None:
                                try:
                                    instore_location_data = json.loads(instore_location_data)
                                except:
                                    instore_location_data = instore_location_data

                                all_store_skus = instore_location_data.get("storeSkus", [])
                                if all_store_skus:
                                    sku = all_store_skus[0]
                                    store_id = f"{int(store_id):04d}"
                                    if sku.get("storeNumber") == store_id:
                                        location = sku.get("aisleBayInfo", {}).get("invLocDescFriendly")
                                        if location:
                                            store_info["aisle_bay_location"] = location

                            service_details["store_details"].append(store_info)

                    # Extract store details only for pickup services
                    if service_type in ["boss"]:
                        service_details["ship_to_store_availability"] = []

                        for store in service.get("locations", []):
                            store_info = {
                                "is_available": store.get("inventory", {}).get("isInStock", False),
                                "curbside_pickup": store.get("curbsidePickupFlag", False),
                                "distance": store.get("distance", False)
                            }

                            service_details["ship_to_store_availability"].append(store_info)

                    # Categorize fulfillment type
                    if service_type in ["bopis", "boss"]:
                        available_fulfillment_services["pickup_services"].append(service_details)
                    elif service_type in ["sth", "bodfs", "express delivery"]:
                        available_fulfillment_services["delivery_services"].append(service_details)

            pickup_services = available_fulfillment_services.get('pickup_services', [])
            store_details = pickup_services[0].get('store_details', "BOSS") if pickup_services else []

            if store_details == []:
                available_fulfillment_services['pickup_services'] = []
            # No store details
            return {"available_fulfillment_services": available_fulfillment_services}
        except Exception as e:
            logger.error(f"Error extracting fulfillment details: {str(e)}")
            return {"available_fulfillment_services": None}

    @staticmethod
    def sanitize_exception_detail(detail):
        """
            Recursively sanitizes values to ensure they are JSON serializable.
            Specifically converts bytes to strings (assuming utf-8).
            Handles basic types, lists, and dictionaries.
            """
        if isinstance(detail, bytes):
            try:
                # Attempt to decode as UTF-8, replace errors
                return detail.decode('utf-8', errors='replace')
            except Exception:
                # Fallback if decoding fails for some reason
                return f"<bytes data (len={len(detail)}) could not be decoded>"
        elif isinstance(detail, dict):
            # Recursively sanitize dictionary values
            return {k: DataFormatUtils.sanitize_exception_detail(v) for k, v in detail.items()}
        elif isinstance(detail, list):
            # Recursively sanitize list items
            return [DataFormatUtils.sanitize_exception_detail(item) for item in detail]
        elif isinstance(detail, (str, int, float, bool, type(None))):
            # Already JSON serializable
            return detail
        else:
            # For other non-serializable types, convert to string representation
            try:
                return str(detail)
            except Exception:
                return f"<unserializable type: {type(detail).__name__}>"

    @staticmethod
    def extract_trending_search_terms(bq_rows):
        result_dict = {}

        try:
            for row in bq_rows:
                store_number = row['store_number']
                last_updated = row.get('last_updated')
                value = row['top_ranked_search_terms']
                # Parse top_ranked_search_terms into a list of search terms
                search_terms = [term.split(": ", 1)[1] for term in value.split("||") if ": " in term]

                result_dict[store_number] = {
                    "lastUpdated": str(last_updated) if last_updated else None,
                    "topRankedSearchTerms": search_terms
                }
        except Exception as e:
            logger.error(f"Error extracting trending search terms: {e}")

        return result_dict

    @staticmethod
    async def extract_appliance_fulfillment(instore_location_data, fulfillment_options):
        try:
            print
        except Exception as e:
            logger.error(f"Error extracting appliance fulfillment details: {str(e)}")
            return {"available_fulfillment_services": None}