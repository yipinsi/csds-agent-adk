"""
Suggested questions generation using pure google.genai library.
Simple parallel LLM call - no agent/tool logic needed.
"""
import logging
import re
import time
from typing import List, Tuple, Dict, Any, Optional

from pydantic import Field, BaseModel
import google.genai
from google.genai import types
from google.genai.errors import ClientError, ServerError

from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.processors.RecommendationDataProcessor import RecommendationDataProcessor
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.common_utils.TrendingSearchTermsManager import TrendingSearchTermManager
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainUtils import LangChainUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptLoader import PromptLoader
from com.homedepot.magic_apron_assistant.utils.audit_utils.AuditMetricsCaptureUtils import AuditMetricsCaptureUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.StaticQuestionsManager import StaticQuestionsManager
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.constants.FeatureSwitch import STATIC_ISQ_ENABLED
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    TEMPERATURE,
    MAX_OUTPUT_TOKENS,
    TOP_P,
    MODEL_NAME_FLASH_025,
    MODEL_NAME_FLASH,
    MODEL_NAME_FLASH_002,
    MODEL_NAME_PRO_002,
    MAX_OUTPUT_TOKENS_FLASH,
    THINKING_BUDGET,
)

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


def _get_genai_client() -> google.genai.Client:
    """Creates Google GenAI client with Vertex AI configuration."""
    return google.genai.Client(
        vertexai=True,
        project=ConfigurationManagerUtils.project_name,
        location=ConfigurationManagerUtils.region
    )


def _get_safety_settings() -> list:
    """Returns safety settings for Google GenAI models as a list."""
    return [
        types.SafetySetting(
            category="HARM_CATEGORY_UNSPECIFIED",
            threshold="BLOCK_LOW_AND_ABOVE"
        ),
        types.SafetySetting(
            category="HARM_CATEGORY_DANGEROUS_CONTENT",
            threshold="BLOCK_MEDIUM_AND_ABOVE"
        ),
        types.SafetySetting(
            category="HARM_CATEGORY_HATE_SPEECH",
            threshold="BLOCK_LOW_AND_ABOVE"
        ),
        types.SafetySetting(
            category="HARM_CATEGORY_HARASSMENT",
            threshold="BLOCK_MEDIUM_AND_ABOVE"
        ),
        types.SafetySetting(
            category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
            threshold="BLOCK_LOW_AND_ABOVE"
        ),
    ]

def _resolve_model_name(model_name: str) -> str:
    """Resolves short model names to full Vertex AI identifiers."""
    if model_name == "flash001":
        return MODEL_NAME_FLASH
    elif model_name == "flash002":
        return MODEL_NAME_FLASH_002
    elif model_name == "flash25":
        return MODEL_NAME_FLASH_025
    elif model_name == "pro002":
        return MODEL_NAME_PRO_002
    else:
        return MODEL_NAME_FLASH_025


async def generate_suggested_questions(validated_input_data, page_type: str, model_name: str) -> Tuple[List[str], Dict[str, Any]]:
    """
    Generate 3 suggested questions based on page context.
    Called in parallel with router agent execution.
    
    Args:
        validated_input_data: Input containing question context (store, item, URL, etc.)
        page_type: "Home", "PLP", or "PIP"
        model_name: LLM model name
        
    Returns:
        Tuple[List[str], Dict]: (questions_list, metadata_dict)
    """
    try:
        # Check if static ISQ feature flag is enabled and this is an initial suggestion request
        is_initial_suggestion = not validated_input_data.questionContext.userQuestion
        static_isq_enabled = await RehubConfigOrchestrator.is_feature_switch_enabled(STATIC_ISQ_ENABLED)

        if page_type == "PIP":
            item_id = validated_input_data.questionContext.itemId
            if not item_id or item_id.strip() == "":
                logger.warning(f"[generate_suggested_questions] Empty item_id for PIP page, skipping")
                return [], {}

            # Static ISQ for PIP initial requests
            if is_initial_suggestion and static_isq_enabled:
                logger.info(f"Static ISQ feature flag is ON for initial request. Returning randomized PIP questions for item_id: {item_id}")
                suggested_questions = await StaticQuestionsManager.get_randomized_questions(context_type="pip", count=3)
                metadata = {
                    "sourceType": "PIP_initialSuggestedQuestions",
                    "channelType": "b2c",
                    "promptTemplateUsed": "STATIC_ISQ_PIP",
                    "isStatic": True
                }
                logger.info(f"Returned {len(suggested_questions)} static PIP questions")
                return suggested_questions, metadata

            return await _generate_pip_questions(item_id, model_name)
        else:
            # Static ISQ for PLP/Home/Content initial requests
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
                return suggested_questions, metadata

            logger.info("Using LLM-based generation for questions")
            return await _generate_plp_homepage_questions(validated_input_data, page_type, model_name)
    except Exception as e:
        logger.exception(f"[generate_suggested_questions] Error: {e}")
        return [], {}


@TracingUtils.traced_process("app.generate_plp_homepage_suggested_questions")
async def _generate_plp_homepage_questions(
    validated_input_data, 
    page_type: str, 
    model_name: str
) -> Tuple[List[str], Dict[str, Any]]:
    """Generate PLP/Homepage suggested questions."""
    
    # Get effective model name (respects overrides, falls back to passed model_name)
    model_name_override = RequestContext.get_effective_model_name() or model_name
    if RequestContext.get_model_override_name():
        logger.info(
            f"_generate_plp_homepage_questions|{RequestContext.get_request_id()}|"
            f"Overriding model from {model_name} to {model_name_override}"
        )
    
    # Extract context
    store_id = validated_input_data.userContext.storeId or ""
    user_question = validated_input_data.questionContext.userQuestion or ""
    url = validated_input_data.pageContext.url or "https://www.homedepot.com/c/military?NCNI-5&searchRedirect=military%20discount"
    recent_search_terms = validated_input_data.questionContext.recentSearchTerms or ""
    
    # Get trending search terms
    trending_search_terms = await TrendingSearchTermManager.get_search_terms_by_store(str(store_id))
    
    # Determine prompt type and metadata
    if not user_question:
        if page_type == "Home":
            prompt_type = "TRENDING_SEARCH_GENERATED_QUESTION"
            prompt_input = {"trending_search_terms": trending_search_terms}
            metadata = {
                "sourceType": "Home_initialSuggestedQuestions",
                "channelType": "b2c",
                "promptTemplateUsed": prompt_type
            }
        else:
            prompt_type = "INITIAL_PLP_CONTENT_GENERATED_QUESTION"
            prompt_input = {"url": url}
            metadata = {
                "sourceType": page_type + "_initialSuggestedQuestions",
                "channelType": "b2c",
                "promptTemplateUsed": prompt_type
            }
    else:
        prompt_type = "PLP_GENERATED_QUESTION"
        prompt_input = {
            "user_question": user_question,
            "recent_search_terms": recent_search_terms,
        }
        metadata = {
            "sourceType": "PLP_SuggestedQuestions",
            "promptTemplateUsed": prompt_type
        }
    
    # Get prompt and generate
    prompt_template = await PromptLoader.get_prompt(prompt_type, model_name_override)
    formatted_prompt = prompt_template.format(**prompt_input)
    
    response_text = await _call_genai_model(
        model_name=model_name_override,
        prompt=formatted_prompt,
        caller_function="_generate_plp_homepage_questions"
    )
    
    questions = _extract_questions(response_text)
    logger.info(f"Generated {len(questions)} questions for store {store_id}")
    
    return questions, metadata


@TracingUtils.traced_process("app.generate_pip_suggested_questions")
async def _generate_pip_questions(item_id: str, model_name: str) -> Tuple[List[str], Dict[str, Any]]:
    """Generate PIP suggested questions with structured output."""
    
    metadata = {
        "sourceType": "PIP_SuggestedQuestions",
        "promptTemplateUsed": "PIP_SUGGESTED_QUESTIONS_PROMPT",
        "isStatic": False
    }
    
    try:
        # Retrieve product details
        product_taxonomy, description, product_label = await RecommendationDataProcessor.get_product_taxonomy_details(item_id)
        suggested_details = await LangChainUtils.suggested_product_details(
            item_id=item_id, 
            store_id="121", 
            zip_code="30339"
        )
        
        # Get effective model name (respects overrides, falls back to passed model_name)
        model_name_override = RequestContext.get_effective_model_name() or model_name
        if RequestContext.get_model_override_name():
            logger.info(
                f"_generate_pip_questions|{RequestContext.get_request_id()}|"
                f"Overriding model from {model_name} to {model_name_override}"
            )
        
        # Get prompt and format
        prompt_template = await PromptLoader.get_prompt("PIP_SUGGESTED_QUESTIONS_PROMPT", model_name_override)
        prompt_input = {
            "product_label": product_label,
            "description": description,
            "product_taxonomy": product_taxonomy,
            "suggested_details": suggested_details
        }
        formatted_prompt = prompt_template.format(**prompt_input)
        
        # Use structured output for PIP
        questions = await _call_genai_model_structured(
            model_name=model_name_override,
            prompt=formatted_prompt,
            output_schema=ProductQuestions,
            caller_function="_generate_pip_questions"
        )
        
        return questions, metadata
        
    except Exception as e:
        logger.exception(f"Error generating PIP questions for item_id={item_id}: {e}")
        return [], {}


async def _call_genai_model(model_name: str, prompt: str, caller_function: str) -> str:
    """Call Google GenAI model and return text response."""
    start_time = time.time()
    
    try:
        full_model_name = _resolve_model_name(model_name)
        
        logger.info(
            f"[_call_genai_model] Calling {full_model_name} | "
            f"temp={TEMPERATURE}, max_tokens={MAX_OUTPUT_TOKENS}, top_p={TOP_P}"
        )
        
        client = _get_genai_client()
        
        config = types.GenerateContentConfig(
            temperature=TEMPERATURE,
            max_output_tokens=MAX_OUTPUT_TOKENS_FLASH if model_name.startswith("flash") else MAX_OUTPUT_TOKENS,
            top_p=TOP_P,
            safety_settings=_get_safety_settings(),
            thinking_config=types.ThinkingConfig(
                thinking_budget=THINKING_BUDGET,
                include_thoughts=False
            ) if model_name.startswith("flash") else None
        )
        
        response = await client.aio.models.generate_content(
            model=full_model_name,
            contents=prompt,
            config=config
        )
        
        latency_ms = (time.time() - start_time) * 1000
        logger.info(f"[_call_genai_model] Completed | latency={latency_ms:.2f}ms")
        
        _capture_genai_metrics(full_model_name, response, latency_ms, caller_function)
        
        return response.text
        
    except (ClientError, ServerError) as e:
        logger.error(f"[_call_genai_model] API error: {e.message}", exc_info=True)
        raise
    except Exception as e:
        logger.exception(f"[_call_genai_model] Unexpected error: {e}")
        raise


async def _call_genai_model_structured(
    model_name: str, 
    prompt: str, 
    output_schema: type, 
    caller_function: str
) -> List[str]:
    """Call Google GenAI model with structured output (Pydantic schema)."""
    start_time = time.time()
    
    try:
        full_model_name = _resolve_model_name(model_name)
        
        logger.info(f"[_call_genai_model_structured] Calling {full_model_name} | schema={output_schema.__name__}")
        
        client = _get_genai_client()
        
        config = types.GenerateContentConfig(
            temperature=TEMPERATURE,
            max_output_tokens=MAX_OUTPUT_TOKENS_FLASH if model_name.startswith("flash") else MAX_OUTPUT_TOKENS,
            top_p=TOP_P,
            safety_settings=_get_safety_settings(),
            response_mime_type="application/json",
            response_schema=output_schema,
            thinking_config=types.ThinkingConfig(
                thinking_budget=THINKING_BUDGET,
                include_thoughts=False
            ) if model_name.startswith("flash") else None
        )
        
        response = await client.aio.models.generate_content(
            model=full_model_name,
            contents=prompt,
            config=config
        )
        
        parsed_response = output_schema.model_validate_json(response.text)
        
        latency_ms = (time.time() - start_time) * 1000
        logger.info(f"[_call_genai_model_structured] Completed | latency={latency_ms:.2f}ms | questions={len(parsed_response.questions)}")
        
        _capture_genai_metrics(full_model_name, response, latency_ms, caller_function)
        
        return parsed_response.questions
        
    except (ClientError, ServerError) as e:
        logger.error(f"[_call_genai_model_structured] API error: {e.message}", exc_info=True)
        raise
    except Exception as e:
        logger.exception(f"[_call_genai_model_structured] Unexpected error: {e}")
        raise


def _capture_genai_metrics(model_name: str, response: Any, latency_ms: float, caller_function: str):
    """Capture metrics mimicking LangChain callback pattern."""
    try:
        usage_metadata = getattr(response, 'usage_metadata', None)
        
        if usage_metadata:
            input_tokens = getattr(usage_metadata, 'prompt_token_count', 0)
            output_tokens = getattr(usage_metadata, 'candidates_token_count', 0)
            total_tokens = getattr(usage_metadata, 'total_token_count', input_tokens + output_tokens)
        else:
            input_tokens = output_tokens = total_tokens = 0
        
        # Mock LangChain response structure for compatibility
        mock_response = type('MockResponse', (), {
            'response_metadata': {
                'model_name': model_name,
                'token_usage': {
                    'prompt_tokens': input_tokens,
                    'completion_tokens': output_tokens,
                    'total_tokens': total_tokens
                }
            },
            'content': response.text if hasattr(response, 'text') else ""
        })()
        
        AuditMetricsCaptureUtils.capture_prompt_inference_metrics(
            model={'model_name': model_name},
            response=mock_response,
            latency_ms=latency_ms,
            default_module_name="genai_suggested_questions",
            caller_function=caller_function,
            prompt_version="v1"
        )
        
        logger.info(
            f"[_capture_genai_metrics] input_tokens={input_tokens}, "
            f"output_tokens={output_tokens}, latency={latency_ms:.2f}ms"
        )
        
    except Exception as e:
        logger.warning(f"[_capture_genai_metrics] Failed to capture metrics: {e}")


def _extract_questions(response_content: str) -> List[str]:
    """Extract numbered questions from LLM response text."""
    text = response_content.strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    text = "\n".join(lines)
    
    pattern = r"^\s*\d+\.\s*(.+?)(?:\n|$)"
    matches = re.findall(pattern, text, re.MULTILINE)
    questions = [match.strip() for match in matches][:3]
    
    return questions


@TracingUtils.traced_process("app.generate_paint_suggested_questions")
async def generate_paint_suggested_questions(
    paint_context: dict,
    session_state: dict,
    model_name: str = "flash025",
    user_question: Optional[str] = None,
    last_agent_response: Optional[str] = None
) -> Tuple[List[str], Dict[str, Any]]:
    """
    Generate paint-specific suggested questions using LLM intelligence.
    Passes full context and lets the model determine the best questions.
    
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
        model_name_override = RequestContext.get_effective_model_name() or model_name
        
        # Build rich context for the LLM to reason about
        selected_color = paint_context.get("selectedColor", {})
        recommended_colors = paint_context.get("recommended_colors", [])
        visualization_comp = paint_context.get("visualizationComponent", {})
        product_lists = paint_context.get("productLists", [])
        
        prompt_input = {
            # Visualization state
            "visualization_state": "VISUALIZED" if paint_context.get("visualization_flag", False) else "NOT_VISUALIZED",
            
            # Product display state
            "products_displayed": "YES" if product_lists else "NO",
            
            # Selected color context
            "selected_color": selected_color.get("name") if selected_color else "None",
            "color_characteristics": ", ".join(selected_color.get("colorCharacteristics", [])) if selected_color else "None",
            
            # Recommended colors context
            "recommended_colors": ", ".join([c.get("name") for c in recommended_colors[:5] if c.get("name")]) or "None",
            
            # Additional context
            "has_room_image": bool(session_state.get("user_uploaded_images")),
            "similar_colors": ", ".join([c.get("name") for c in visualization_comp.get("similarColors", [])[:3] if c.get("name")]) or "None",
            
            # Current conversation context (CRITICAL for dynamic questions)
            "user_question": user_question or "None",
            "last_agent_response": (last_agent_response[:300] + "...") if last_agent_response and len(last_agent_response) > 300 else (last_agent_response or "None"),
            
            # Chat history summary
            "chat_history_summary": _extract_chat_history_text(session_state)[:800] or "No conversation yet",
        }
        
        prompt_template = await PromptLoader.get_prompt("PAINT_SUGGESTED_QUESTIONS_PROMPT", model_name_override)
        formatted_prompt = prompt_template.format(**prompt_input)
        
        questions = await _call_genai_model_structured(
            model_name=model_name_override,
            prompt=formatted_prompt,
            output_schema=PaintQuestionsResponse,
            caller_function="generate_paint_suggested_questions"
        )
        
        logger.info(f"[Paint] Generated suggested questions: {questions}")
        return questions[:3], metadata
        
    except Exception as e:
        logger.exception(f"[generate_paint_suggested_questions] Error: {e}")
        return [], {}


def _extract_chat_history_text(session_state: dict) -> str:
    """Extract chat history text for LLM context."""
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