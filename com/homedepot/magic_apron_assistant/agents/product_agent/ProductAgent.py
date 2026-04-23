# ProductAgent.py - Converted to Google ADK
import json
import logging
from typing import Optional

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmResponse, LlmRequest
from google.adk.planners import BuiltInPlanner
from google.adk.tools import AgentTool
from google.genai import types

from com.homedepot.magic_apron_assistant.agents.common import configs
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    MODEL_NAME_FLASH_025,
    MODEL_NAME_FLASH,
    MODEL_NAME_FLASH_002,
    MODEL_NAME_PRO_002,
    MAX_OUTPUT_TOKENS_FLASH,
    TEMPERATURE,
    TOP_P,
    THINKING_BUDGET,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgentPrompts import (
    PRODUCT_AGENT_PROMPT,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.tools.fulfillment_tool import (
    get_fulfillment_and_aisle_and_bay_info,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.tools.product_details_specification_tool import (
    get_product_information,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.tools.product_recommendation_tool import (
    get_similar_alternative_products,
    get_complementary_accessory_products,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.tools.product_search_tool import (
    get_product_search,
    get_product_search_with_filter,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.tools.project_guide_tool import (
    create_project_guide_agent,
)

# Import product agent tools
from com.homedepot.magic_apron_assistant.agents.product_agent.tools.return_policy_tool import (
    get_policy_and_customer_service_info,
)
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.processors.RecommendationDataProcessor import (
    RecommendationDataProcessor,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import (
    RehubConfigOrchestrator,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import (
    RequestContext,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import (
    AsyncUtilsTasks,
)

logger = logging.getLogger(__name__)


def product_agent_before_model_callback(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> Optional[LlmResponse]:
    """
    Before model callback that intercepts project guide tool output and returns it directly
    ONLY when it's the sole tool called (no other tools in the same turn).

    This prevents the LLM from summarizing or modifying the project guide content when
    it's the only tool response, ensuring detailed installation instructions are returned
    exactly as generated.

    When multiple tools are called (including project guide), returns None to allow
    the agent to summarize all tool outputs together.

    Returns:
        LlmResponse with project guide content if it's the only tool, None otherwise
    """

    # Check if the LAST content in the conversation contains function responses
    if not llm_request.contents:
        return None

    last_content = llm_request.contents[-1]
    if not last_content.parts:
        return None

    llm_request.config = llm_request.config or types.GenerateContentConfig()
    if llm_request.config.labels is None:
        llm_request.config.labels = {}
    llm_request.config.labels["application_name"] = Constants.SERVICE_NAME
    llm_request.config.labels["maa_traffic_type"] = RequestContext.get_traffic_type()

    # Collect all function responses from the last content
    function_responses = []
    project_guide_output = None

    for part in last_content.parts:
        if hasattr(part, "function_response") and part.function_response is not None:
            function_response_obj = part.function_response
            function_name = function_response_obj.name
            function_responses.append(function_name)

            # Check if this is the project guide agent tool
            # AgentTool uses the agent's name as the function name
            if function_name == "get_project_guide":
                # Extract the response from the AgentTool
                if (
                    hasattr(function_response_obj, "response")
                    and function_response_obj.response
                ):
                    # AgentTool returns the final agent response directly as a string or dict
                    if isinstance(function_response_obj.response, str):
                        project_guide_output = function_response_obj.response
                    elif isinstance(function_response_obj.response, dict):
                        # Try common response keys
                        project_guide_output = (
                            function_response_obj.response.get("result")
                            or function_response_obj.response.get("response")
                            or function_response_obj.response.get("text")
                            or str(function_response_obj.response)
                        )
                    else:
                        project_guide_output = str(function_response_obj.response)

                    logger.info(
                        f"[ProjectGuideCallback] Extracted guide output: {len(project_guide_output)} chars"
                    )

    # Only return directly if project guide is the ONLY tool called
    if (
        project_guide_output
        and len(function_responses) == 1
        and function_responses[0] == "get_project_guide"
    ):
        logger.info(
            "[ProjectGuideCallback] Project guide is the only tool called - returning guide directly"
        )

        # Return an LlmResponse to skip the LLM summarization call
        return LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part(text=project_guide_output)],
            )
        )

    # If multiple tools were called (including project guide), log and allow normal processing
    if project_guide_output and len(function_responses) > 1:
        logger.info(
            f"[ProjectGuideCallback] Project guide + {len(function_responses)-1} other tool(s) called: {function_responses} - allowing agent to summarize"
        )

    # Return None to allow normal LLM processing
    return None


async def product_agent_before_agent_callback(
    callback_context: CallbackContext,
) -> Optional[types.Content]:
    """
    Before product agent callback to:
    1. Handle ISQ Deals shortcut - return predefined response without LLM call
    2. Fetch and cache product context in state if item_id present
    """

    agent_name = callback_context.agent_name
    invocation_id = callback_context.invocation_id
    current_state = callback_context.state
    user_content = callback_context.user_content

    # Extract user context
    user_question = ""
    if user_content and hasattr(user_content, "parts") and user_content.parts:
        user_question = user_content.parts[0].text or ""

    request_json = {}
    try:
        request_json = json.loads(current_state["request_json"])
    except Exception as e:
        logger.error(
            f"[ProductAgent] Failed to extract and parse validated_input_data from current_state: {e}"
        )

    store_id = str(
        request_json.get("userContext", {}).get("storeId", "121")
    )  # Default store ID
    store_zip = str(
        request_json.get("userContext", {}).get("zipCode", "30339")
    )  # Default store ZIP
    item_id_raw = request_json.get("questionContext", {}).get("itemId")
    item_id = str(item_id_raw) if item_id_raw else None  # Keep as None if not provided

    # Check for Deals question
    if await RehubConfigOrchestrator.is_feature_switch_enabled(
        FeatureSwitch.ISQ_DEALS_ENABLED
    ):
        isq_deals_question = (
            await RehubConfigOrchestrator.get_value_from_config_service(
                configs.ISQ_DEALS_QUESTION, configs.DEFAULT_ISQ_DEALS_QUESTION
            )
        )
        isq_deals_response = (
            await RehubConfigOrchestrator.get_value_from_config_service(
                configs.ISQ_DEALS_RESPONSE, configs.DEFAULT_ISQ_DEALS_RESPONSE
            )
        )
        if (
            user_question
            and isq_deals_question
            and user_question.strip().lower() == isq_deals_question.strip().lower()
        ):
            final_response = types.Content(
                parts=[types.Part(text=isq_deals_response)],
                role="model",  # Assign model role to the overriding response
            )
            # Update state variables with final response context
            callback_context.state["intent"] = "Deals"
            callback_context.state["clarifying_question"] = ""
            callback_context.state["item_ids"] = []

            logger.info(
                f"ISQ Deals question detected. Question: {user_question} Returning predefined response."
            )
            return final_response

    # Fetch and Cache Product Context in State
    product_taxonomy = ""
    product_description = ""
    product_label = ""
    if item_id:
        # Fetch taxonomy details
        taxonomy_data = await AsyncUtilsTasks.run_async_task(
            RecommendationDataProcessor.get_product_taxonomy_details(item_id)
        )

        if not taxonomy_data or len(taxonomy_data) < 3:
            raise ValueError("Invalid product taxonomy details")

        product_taxonomy, product_description, product_label = taxonomy_data

    # Update state with store context
    callback_context.state["user_question"] = user_question
    callback_context.state["store_id"] = store_id
    callback_context.state["store_zip"] = store_zip
    callback_context.state["item_id"] = item_id or "N/A"
    # Ensure intent list is initialized for tool tracking (not set by ADK web sessions)
    if "intent" not in callback_context.state:
        callback_context.state["intent"] = []

    # Inject context into user message (user message > system instruction for per-request context
    if user_content and hasattr(user_content, "parts") and user_content.parts:
        original_text = user_content.parts[0].text or ""

        if item_id:
            context_lines = [
                "The customer is currently viewing this product:",
                f"item_id: {item_id}",
                f"store_id: {store_id}",
                f"store_zip: {store_zip}",
            ]
            if product_label:
                context_lines.append(f"product_name: {product_label}")
            if product_taxonomy:
                context_lines.append(f"product_taxonomy: {product_taxonomy}")
            if product_description:
                context_lines.append(f"product_description: {product_description}")

            context_suffix = "\n".join(context_lines) + "\n"
        else:
            context_suffix = f"The customer's local store is {store_id} (zip: {store_zip}).\nstore_id: {store_id}\nstore_zip: {store_zip}\n"

        user_content.parts[0].text = (
            f"Customer question:\n{original_text}\n\n{context_suffix}"
        )

    return None


def create_product_agent(
    model_name: str,
) -> LlmAgent:
    """
    Creates the product agent using Google ADK.

    Args:
        model_name: The model identifier (e.g., 'flash025', 'pro002')
        session_service: Session service for persistence (optional)

    Returns:
        Configured LlmAgent instance
    """

    # Map model name to full model identifier
    model_name = model_name or "flash025"
    MODEL_NAME = MODEL_NAME_FLASH_025
    if model_name == "flash001":
        MODEL_NAME = MODEL_NAME_FLASH
    elif model_name == "flash002":
        MODEL_NAME = MODEL_NAME_FLASH_002
    elif model_name == "flash25":
        MODEL_NAME = MODEL_NAME_FLASH_025
    elif model_name == "pro002":
        MODEL_NAME = MODEL_NAME_PRO_002

    tools = [
        get_policy_and_customer_service_info,
        get_fulfillment_and_aisle_and_bay_info,
        get_product_information,
        get_product_search,
        get_product_search_with_filter,
        get_similar_alternative_products,
        get_complementary_accessory_products,
        AgentTool(agent=create_project_guide_agent()),  # Project Guide Tool
    ]

    # Default tools list if not provided
    if tools is None:
        tools = []
        logger.warning("[ProductAgent] No tools provided for the product agent")

    # Log tool configuration
    tool_names = [getattr(t, "name", str(type(t).__name__)) for t in tools]
    logger.info(
        f"[ProductAgent] Creating product agent with model={MODEL_NAME}, tools={tool_names}"
    )

    return LlmAgent(
        model=MODEL_NAME,
        generate_content_config=types.GenerateContentConfig(
            max_output_tokens=MAX_OUTPUT_TOKENS_FLASH,
            temperature=TEMPERATURE,
            top_p=TOP_P,
        ),
        planner=BuiltInPlanner(
            thinking_config=types.ThinkingConfig(thinking_budget=THINKING_BUDGET)
        ),  # Disable thinking
        name="product_agent",
        description="A product expert agent that helps customers with product search, recommendations, specifications, fulfillment, project guidance, policy, services, online shopping, and other general inquiries.",
        instruction=PRODUCT_AGENT_PROMPT,
        tools=tools,
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
        before_agent_callback=product_agent_before_agent_callback,
        before_model_callback=product_agent_before_model_callback,
    )
