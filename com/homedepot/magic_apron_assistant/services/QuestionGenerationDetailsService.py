import logging
from collections import OrderedDict

from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.exceptions.internal import SuggestedQuestionsGenerationError
from com.homedepot.magic_apron_assistant.generate_questions.GenerateQuestions import GenerateQuestions
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantInput import MagicApronAssistantInput
from com.homedepot.magic_apron_assistant.constants.FeatureSwitch import B2B_NO_ISQ_EXPERIENCE
from com.homedepot.magic_apron_assistant.constants.Constants import B2B_user

logger = logging.getLogger(__name__)

class QuestionGenerationDetailsService:
    # Retrieve the query parameter
    def __init__(self):
        pass

    @staticmethod
    async def process_question_generation_request(model_name, validated_input_data):
        final_output = {}
        user_question = validated_input_data.questionContext.userQuestion
        is_initial_request = not user_question
        is_initial_request = not user_question


        try:
            # Extract required fields from validated input data
            #mcvis_id=validated_input_data.userContext.userIdentities.mcvisId
            store_id = validated_input_data.userContext.storeId
            item_id = validated_input_data.questionContext.itemId
            zip_code = validated_input_data.userContext.zipCode
            user_question = validated_input_data.questionContext.userQuestion
            page_type = validated_input_data.pageContext.pageType
            suggested_questions = []
            has_installation = False
            # Process request based on page type
            if await RehubConfigOrchestrator.is_feature_switch_enabled(B2B_NO_ISQ_EXPERIENCE) and RequestContext.get_customer_type() == B2B_user:
                logger.info(f"B2B_NO_ISQ_EXPERIENCE is enabled and customer is B2B. Returning empty suggested questions")
                final_output = QuestionGenerationDetailsService.construct_final_response(
                    validated_input_data=validated_input_data,
                    model_name=model_name,
                    suggested_questions=suggested_questions)
                return final_output


            if page_type in ["Home", "PLP", "Content"]:
                suggested_questions, metadata, _ = await GenerateQuestions.generate_plp_homepage_suggested_questions(validated_input_data, model_name)
            elif page_type == "PIP":
                suggested_questions, metadata, has_installation = await GenerateQuestions.generate_pip_suggested_question(item_id,
                                                                                                        model_name,
                                                                                                        store_id,
                                                                                                        is_initial_request)

            if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.ISQ_DEALS_ENABLED):
                suggested_questions = await GenerateQuestions.inject_deals_question(validated_input_data, suggested_questions, has_installation)

            logger.info(
                f"Extracted Data - Store ID: {store_id}, Item ID: {item_id}, Zip Code: {zip_code}, Question: {user_question}")

            # Construct final response including suggested questions
            final_output = QuestionGenerationDetailsService.construct_final_response(
                                                                         validated_input_data=validated_input_data,
                                                                         model_name=model_name,
                                                                         suggested_questions=suggested_questions,
                                                                         suggested_metadata=metadata)
            return final_output

        except MagicApronException:
            raise
        except Exception as e:
            logger.exception("Error in construct_final_response in SearchDetailsService: "+"%s", e, exc_info=True)
            raise SuggestedQuestionsGenerationError(ExceptionHandlingUtils.format_traceback(e))

    @staticmethod
    def construct_final_response(validated_input_data, model_name,suggested_questions, suggested_metadata = None):
        """
        Prepares the final output JSON for Magic Apron Assistant, including product details.

        Args:
            validated_input_data (MagicApronAssistantInput): The Pydantic-validated input final_output.
            model_name (str): The name of the model used for response generation.

        Returns:
            dict: The final output JSON adhering to the expected schema.
        """
        final_output ={}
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
            follow_up_questions = []

            if validated_input_data.questionContext.userQuestion:
                user_question = validated_input_data.questionContext.userQuestion

            # Generate follow-up questions if applicable
            if validated_input_data.followUpQuestions:
                follow_up_questions = []  # Placeholder for follow-up user_question logic

            # Construct the final output JSON
            final_output = OrderedDict({
                "userContext": user_context,
                "pageContext": page_context,
                "suggestedQuestions": suggested_questions,
                "suggestedQuestionsMetadata": suggested_metadata,
                "followUpQuestions": follow_up_questions,
            })

        except Exception as e:
            logger.exception("Error in construct_final_response in SearchDetailsService: %s", str(e), exc_info=True)
        finally:
            return final_output