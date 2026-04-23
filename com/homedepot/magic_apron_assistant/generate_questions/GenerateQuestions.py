import json
import logging
import re
from typing import List, Optional

from langchain_google_vertexai import ChatVertexAI
from pydantic import Field, BaseModel

from com.homedepot.magic_apron_assistant.agents.common import configs
from com.homedepot.magic_apron_assistant.constants import ConfigOptions, Constants
from com.homedepot.magic_apron_assistant.constants.FeatureSwitch import STATIC_ISQ_ENABLED
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.InstallationServiceUtils import InstallationServiceUtils

from com.homedepot.magic_apron_assistant.processors.RecommendationDataProcessor import RecommendationDataProcessor
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.common_utils.TrendingSearchTermsManager import TrendingSearchTermManager
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainUtils import LangChainUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptLoader import PromptLoader
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptUtils import PromptUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.ModelLoaderUtils import ModelLoaderUtils
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    TEMPERATURE,
    MAX_OUTPUT_TOKENS,
    TOP_P,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.StaticQuestionsManager import StaticQuestionsManager


from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantInput import MagicApronAssistantInput

from com.homedepot.magic_apron_assistant.utils.database_utils.BigTableUtils import BigTableUtils



logger = logging.getLogger(__name__)


class ProductQuestions(BaseModel):
    """Collection of questions with constraints."""
    questions: List[str] = Field(
        description="Exactly 3 specific, relevant, and actionable questions",
    )


class PaintQuestionsResponse(BaseModel):
    """Paint suggested questions with inferred context from chat history."""
    questions: List[str] = Field(
        description="Exactly 3 suggested prompts for the paint journey",
    )
    inferred_room_type: Optional[str] = Field(
        default=None,
        description="Room type inferred from conversation: bedroom, living room, kitchen, bathroom, office, garage, exterior, dining room, hallway, laundry, basement, kids room. None if not mentioned.",
    )


class GenerateQuestions:


    @staticmethod
    @TracingUtils.traced_process("app.generate_plp_homepage_suggested_questions")
    async def generate_plp_homepage_suggested_questions(validated_input_data, model_name):
        """
        Executes the complete pipeline for generating questions.

        When static ISQ feature flag is ON and no user question is present (initial suggestions),
        returns randomized questions from curated list. Otherwise, uses LLM-based generation.

        Args:
            model (object): The loaded LLM instance.
            validated_input_data (object): Input final_output containing user_question context.

        Returns:
            tuple: (list of questions, dict of metadata)

        Example Usage:
            questions = GenerateQuestions.generate_questions(model, validated_input_data)
            :param validated_input_data:
            :param model_name:
        """
        # TODO remove after all stages are released
        # model_name_override = await RehubConfigOrchestrator.get_value_from_config_service(ConfigOptions.OVERRIDE_MODEL_NAME, model_name)
        model_name_override = RequestContext.get_effective_model_name()
        if RequestContext.get_model_override_name():
            logger.info(f"{LangChainUtils.get_function_name(1)}|{RequestContext.get_request_id()}|Overriding model name from {model_name} to {model_name_override}")
        model = ModelLoaderUtils.load_model(model_name_override, TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)
        store_id = validated_input_data.userContext.storeId

        if store_id == '' or store_id == None or len(store_id) == 0:
            store_id = "not localized"

        trending_search_terms = await TrendingSearchTermManager.get_search_terms_by_store(store_id)
        page_type = validated_input_data.pageContext.pageType

        # Check if static ISQ feature flag is enabled and this is an initial suggestion request
        is_initial_suggestion = not validated_input_data.questionContext.userQuestion
        static_isq_enabled = await RehubConfigOrchestrator.is_feature_switch_enabled(STATIC_ISQ_ENABLED)
        
        if is_initial_suggestion and static_isq_enabled:
            logger.info(f"Static ISQ feature flag is ON. Returning randomized questions for page type: {page_type}")
            suggested_questions = await StaticQuestionsManager.get_randomized_questions(context_type="general", count=3)
            metadata = {
                "sourceType": page_type + "_initialSuggestedQuestions",
                "channelType": "b2c",
                "promptTemplateUsed": "STATIC_ISQ_GENERAL",
                "isStatic": True
            }
            logger.info(f"Returned {len(suggested_questions)} static questions for {page_type} page")
            return suggested_questions, metadata, False

        logger.info("Using LLM-based generation for questions")

        ## url will be passed by FE via validated_input_data
        url = validated_input_data.pageContext.url
        if url is None or url == '':
            url = "https://www.homedepot.com/c/military?NCNI-5&searchRedirect=military%20discount"



        session_id = validated_input_data.userContext.sessionId or None
        user_id = validated_input_data.userContext.userIdentities.svocId or validated_input_data.userContext.userIdentities.mcvisId


        if not validated_input_data.questionContext.userQuestion:

            if page_type == "Home":

                suggested_questions_prompt = "TRENDING_SEARCH_GENERATED_QUESTION"
                prompt_input = {
                    "trending_search_terms": trending_search_terms
                }
                metadata = {
                    "sourceType": "Home_initialSuggestedQuestions",
                    "channelType": "b2c",
                    "promptTemplateUsed": "TRENDING_SEARCH_GENERATED_QUESTION",
                    "isStatic": False
                }

            else:

                suggested_questions_prompt = "INITIAL_PLP_CONTENT_GENERATED_QUESTION"
                prompt_input = {
                    "url": url
                }
                metadata = {
                    "sourceType": page_type + "_initialSuggestedQuestions",
                    "channelType": "b2c",
                    "promptTemplateUsed": "INITIAL_PLP_CONTENT_GENERATED_QUESTION",
                    "isStatic": False
                }

        else:

            suggested_questions_prompt = "PLP_GENERATED_QUESTION"
            prompt_input = {
                "user_question": validated_input_data.questionContext.userQuestion,
                "recent_search_terms": validated_input_data.questionContext.recentSearchTerms,
            }

            metadata = {
                "sourceType": "PLP_SuggestedQuestions",
                # "channelType": "b2c",
                "promptTemplateUsed": "PLP_GENERATED_QUESTION",
                "isStatic": False
            }

        response = await PromptUtils.process_prompt_with_model(model=model, prompt_input=prompt_input,
                                                               prompt_template=await PromptLoader.get_prompt(suggested_questions_prompt, model_name_override))
        suggested_questions = GenerateQuestions.extract_questions(response)
        logger.info(f"Suggested questions: {suggested_questions}for search terms: {trending_search_terms} for store {store_id}")
        return suggested_questions, metadata, False

    @staticmethod
    @TracingUtils.traced_process("app.generate_pip_suggested_question")
    async def generate_pip_suggested_question(item_id, model_name, store_id=None, is_initial_request=False):
        """
        Generates suggested questions for Product Information Pages (PIP).
        
        When static ISQ feature flag is ON and this is an initial request (no prior conversation),
        returns randomized questions from curated PIP list. Otherwise, uses LLM-based generation
        based on product details.

        If installation services are available for the product, one of the questions will be:
        "Do you offer installation for this?"

        Args:
            item_id (str): The product's OMS ID.
            model_name (str): The name of the LLM model to use.
            store_id (str, optional): The store ID. Defaults to Constants.DEFAULT_STORE_ID if not provided.
            is_initial_request (bool): Whether this is the first question generation (default: False).

        Returns:
            tuple: (list of questions, dict of metadata, bool hasInstallationService)
        """
        try:
            # Check if installation services are available for this product
            has_installation = await InstallationServiceUtils.has_installation_services(item_id, store_id)

            # Check if static ISQ feature flag is enabled and this is an initial request
            static_isq_enabled = await RehubConfigOrchestrator.is_feature_switch_enabled(STATIC_ISQ_ENABLED)
            
            if is_initial_request and static_isq_enabled:
                logger.info(f"Static ISQ feature flag is ON for initial request. Returning randomized PIP questions for item_id: {item_id}")
                suggested_questions = await StaticQuestionsManager.get_randomized_questions(context_type="pip", count=3)
                
                # If installation services are available, replace the first question
                if has_installation and suggested_questions:
                    suggested_questions[0] = Constants.ISQ_INSTALLATION_QUESTION
                    logger.info(f"Replaced first static question with installation question for item_id: {item_id}")

                    # interim till we have the audit functionality for ISQs
                    logger.info(
                            f"HomeServicesISQ generated | "
                            f"pageType=PIP | suggestedQuestions={str(suggested_questions)}"
                        )

                metadata = {
                    "sourceType": "PIP_initialSuggestedQuestions",
                    "channelType": "b2c",
                    "promptTemplateUsed": "STATIC_ISQ_PIP",
                    "isStatic": True,
                    "hasInstallationService": has_installation
                }
                logger.info(f"Returned {len(suggested_questions)} static PIP questions")
                return suggested_questions, metadata, has_installation
            
            logger.info("Using LLM-based generation for PIP questions")

            metadata = {
                "sourceType": "PIP_SuggestedQuestions",
                # "channelType": "b2c",
                "promptTemplateUsed": "PIP_SUGGESTED_QUESTIONS_PROMPT",
                "isStatic": False,
                "hasInstallationService": has_installation
            }

            # Retrieves product details such as taxonomy, description, and label
            product_taxonomy, description, product_label = await RecommendationDataProcessor.get_product_taxonomy_details(item_id)
            # Retrieves suggested product details.
            suggested_details = await LangChainUtils.suggested_product_details(item_id=item_id, store_id="121", zip_code="30339")

            model_name_override = RequestContext.get_effective_model_name()
            if RequestContext.get_model_override_name():
                logger.info(f"{LangChainUtils.get_function_name(1)}|{RequestContext.get_request_id()}|Overriding model name from {model_name} to {model_name_override}")
            model: ChatVertexAI = ModelLoaderUtils.load_model(model_name_override, TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)
            prompt_input = {
                "product_label": product_label,
                "description": description,
                "product_taxonomy": product_taxonomy,
                "suggested_details": suggested_details
            }
            response: ProductQuestions = await PromptUtils.process_prompt_with_structured_output(model=model,
                                                                                                 prompt_input=prompt_input,
                                                                                                 prompt_template=await PromptLoader.get_prompt(
                                                                                                "PIP_SUGGESTED_QUESTIONS_PROMPT",
                                                                                                     model_name_override),
                                                                                                output_schema=ProductQuestions)
            
            suggested_questions = list(response.questions)

            return suggested_questions, metadata, has_installation

        except Exception as e:
            logger.exception("Error in generate_pip_suggested_question %s", e, exc_info=True)
            return [], {}

    @staticmethod
    @TracingUtils.traced_process("app.generate_paint_suggested_questions")
    async def generate_paint_suggested_questions(
        paint_context: dict,
        session_state: dict,
        model_name: str = "flash025",
        user_question: str = None,
        last_agent_response: str = None
    ) -> tuple[list, dict]:
        """
        Generate paint-specific suggested questions using LLM.
        
        Args:
            paint_context: The built paint context with colors, visualization, etc.
            session_state: The current session state
            model_name: The model to use for generation
            user_question: The current user question for dynamic context
            last_agent_response: The agent's last response for context continuity
            
        Returns:
            Tuple of (suggested_questions list, metadata dict)
        """
        metadata = {
            "sourceType": "Paint_SuggestedQuestions",
            "promptTemplateUsed": "PAINT_SUGGESTED_QUESTIONS_PROMPT"
        }
        
        try:
            # Extract context for prompt
            has_image = bool(session_state.get("user_uploaded_images"))
            has_visualization = paint_context.get("visualization_flag", False)
            
            selected_color = paint_context.get("selectedColor", {})
            selected_color_name = selected_color.get("name", "None") if selected_color else "None"
            color_characteristics = selected_color.get("colorCharacteristics", []) if selected_color else []
            
            recommended_colors = paint_context.get("recommended_colors", [])
            recommended_names = [c.get("name") for c in recommended_colors[:5] if c.get("name")]
            
            similar_colors = paint_context.get("visualizationComponent", {}).get("similarColors", [])
            similar_names = [c.get("name") for c in similar_colors[:3] if c.get("name")]
            
            # Extract chat history summary for LLM to infer room type
            chat_history_text = GenerateQuestions._extract_chat_history_text(session_state)
            
            # Determine visualization state
            if has_visualization:
                visualization_state = "VISUALIZED"
            elif has_image and recommended_colors:
                visualization_state = "HAS_COLORS_AND_IMAGE"
            elif recommended_colors:
                visualization_state = "HAS_COLORS_ONLY"
            elif has_image:
                visualization_state = "HAS_IMAGE_ONLY"
            else:
                visualization_state = "FRESH_START"
            
            # Load model
            model_name_override = RequestContext.get_effective_model_name()
            if RequestContext.get_model_override_name():
                logger.info(f"generate_paint_suggested_questions|{RequestContext.get_request_id()}|Overriding model name from {model_name} to {model_name_override}")
            model = ModelLoaderUtils.load_model(model_name_override, TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)
            
            prompt_input = {
                "visualization_state": visualization_state,
                "selected_color": selected_color_name,
                "color_characteristics": ", ".join(color_characteristics) if color_characteristics else "None",
                "has_room_image": "Yes" if has_image else "No",
                "recommended_colors": ", ".join(recommended_names) if recommended_names else "None",
                "similar_colors": ", ".join(similar_names) if similar_names else "None",
                "chat_history_summary": chat_history_text[:1000] if chat_history_text else "No conversation history",
                # Current conversation context (CRITICAL for dynamic questions)
                "user_question": user_question or "None",
                "last_agent_response": (last_agent_response[:300] + "...") if last_agent_response and len(last_agent_response) > 300 else (last_agent_response or "None"),
            }
            
            response: PaintQuestionsResponse = await PromptUtils.process_prompt_with_structured_output(
                model=model,
                prompt_input=prompt_input,
                prompt_template=await PromptLoader.get_prompt("PAINT_SUGGESTED_QUESTIONS_PROMPT", model_name_override),
                output_schema=PaintQuestionsResponse
            )
            
            inferred_room = response.inferred_room_type
            logger.info(f"Paint suggested questions generated: {response.questions}, inferred_room_type: {inferred_room}")
            return response.questions[:3], metadata
            
        except Exception as e:
            logger.exception("Error in generate_paint_suggested_questions %s", e, exc_info=True)
            # Fallback to rule-based questions
            return GenerateQuestions._fallback_paint_questions(paint_context, session_state), metadata

    @staticmethod
    def _extract_chat_history_text(session_state: dict) -> str:
        """
        Extract chat history text for LLM context.
        
        Returns:
            Concatenated chat history string
        """
        chat_history = session_state.get("summarized_chat_history", [])
        if not chat_history:
            chat_history = session_state.get("_paint_chat_history", [])
        
        chat_text = ""
        for msg in chat_history:
            if isinstance(msg, dict):
                human_msg = msg.get("human", "")
                ai_msg = msg.get("ai", "")
                content = msg.get("content", "")
                if human_msg:
                    chat_text += f"User: {human_msg}\n"
                if ai_msg:
                    chat_text += f"Assistant: {ai_msg}\n"
                if content and not human_msg and not ai_msg:
                    chat_text += f"{content}\n"
            else:
                content = getattr(msg, "content", "")
                if content:
                    chat_text += f"{content}\n"
        
        return chat_text.strip()

    @staticmethod
    def _fallback_paint_questions(paint_context: dict, session_state: dict) -> list:
        """Fallback rule-based suggested prompts if LLM fails.
        
        These are phrased as USER statements/requests (what the user would say),
        not as questions from the assistant.
        """
        has_image = bool(session_state.get("user_uploaded_images"))
        has_colors = bool(paint_context.get("recommended_colors"))
        has_visualization = paint_context.get("visualization_flag", False)
        selected_color = paint_context.get("selectedColor", {})
        selected_color_name = selected_color.get("name") if selected_color else None
        
        if has_visualization and selected_color_name:
            return [f"Shop {selected_color_name} paint", "Show me similar colors", "What accent colors go with this?"]
        elif has_colors and has_image:
            return ["Tell me about these colors", "Show me different options", "What finishes are available?"]
        elif has_colors:
            return ["Tell me more about this color", "Show me similar shades", "Shop this color"]
        elif has_image:
            return ["Suggest colors for this image", "Show me trending paint colors", "I want calming colors"]
        else:
            return ["Help me choose a paint color", "Show me trending colors", "I want neutral paint options"]


    @staticmethod
    def extract_questions(response_content):
        """
        Extracts numbered questions from a given text, ensuring UX-compliant formatting.

        Args:
            response_content (str): The text containing questions to be extracted.

        Returns:
            list: A list of up to three extracted questions.

        Notes:
            - Enforces a maximum of three questions to align with UX guidelines.
            - Handles numbered lists formatted with a dot (e.g., "1. Question").

        Example Usage:
            extracted_questions = GenerateQuestions.extract_questions(response_text)
        """
        text = response_content.strip()
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        text = "\n".join(lines)

        pattern = r"^\s*\d+\.\s*(.+?)(?:\n|$)"  # Matches lines starting with a number and a dot
        matches = re.findall(pattern, text, re.MULTILINE)
        questions = [match.strip() for match in matches][:3]

        return questions

    @staticmethod
    async def inject_deals_question(validated_input_data, suggested_questions, has_installation=False):
        session_id = validated_input_data.userContext.sessionId or None
        user_id = validated_input_data.userContext.userIdentities.svocId or validated_input_data.userContext.userIdentities.mcvisId

        # Validate whether this user_id + session_id pair already exists in storage.
        # has_existing_session returns True for returning users and False for new / first-time users.
        is_new_session = not DataFormatUtils.has_existing_session(user_id, session_id)

        if is_new_session:
            deals_question = await RehubConfigOrchestrator.get_value_from_config_service(configs.ISQ_DEALS_QUESTION,
                                                                                             configs.DEFAULT_ISQ_DEALS_QUESTION)
            index = 1 if has_installation else 0
            logger.info(f"Placing deals question at position {index}: {deals_question}")

            if not suggested_questions:
                return [deals_question]

            if index < len(suggested_questions):
                suggested_questions[index] = deals_question
            else:
                suggested_questions.append(deals_question)

        return suggested_questions

