import logging
from typing import Optional

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmResponse, LlmRequest
from google.adk.planners import BuiltInPlanner
from google.genai import types

from com.homedepot.magic_apron_assistant.agents.common.configs import (
    MODEL_NAME_FLASH,
    MODEL_NAME_FLASH_002,
    MODEL_NAME_FLASH_025,
    MODEL_NAME_PRO_002,
    MAX_OUTPUT_TOKENS_FLASH,
    ZERO_TEMPERATURE,
    TOP_P,
    THINKING_BUDGET
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.PaintAgent import create_paint_agent
from com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgent import create_product_agent
from com.homedepot.magic_apron_assistant.agents.router_agent.RouterAgentPrompts import (
    ROUTER_AGENT_PROMPT,
    ROUTER_AGENT_PROMPT_NO_PAINT,
)
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext

logger = logging.getLogger(__name__)

def before_model_prompt_modifier(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> Optional[LlmResponse]:
    """
        Inspects/modifies the LLM request to ensure router always transfers to subagent.

        **Note**: before_model_callback (and after) happens AFTER plugin callbacks. So if using
        LangSmithPlugin, those traces will show the original instruction before modification.
    """

    agent_name = callback_context.agent_name
    
    # Get the system instruction from config
    original_instruction = llm_request.config.system_instruction or types.Content(role="system", parts=[])
    
    # Ensure system_instruction is Content type
    if not isinstance(original_instruction, types.Content):
        original_instruction = types.Content(role="system", parts=[types.Part(text=str(original_instruction))])
    if not original_instruction.parts:
        original_instruction.parts.append(types.Part(text=""))
    
    # Get the current instruction text
    instruction_text = original_instruction.parts[0].text or ""

    # Check if ADK injected the subagent transfer instructions
    if "You have a list of other agents to transfer to:" in instruction_text:
        logger.info(f"[Callback] Detected ADK subagent instructions in {agent_name}, modifying...")
        
        # Remove the part that allows router to answer directly
        instruction_text = instruction_text.replace(
            "If you are the best to answer the question according to your description, you\ncan answer it.\n\n",
            ""
        )
        
        # Replace the conditional transfer logic with mandatory transfer
        old_transfer_text = (
            "If another agent is better for answering the question according to its\n"
            "description, call `transfer_to_agent` function to transfer the\n"
            "question to that agent. When transferring, do not generate any text other than\n"
            "the function call."
        )
        
        new_transfer_text = (
            "You MUST call `transfer_to_agent` function to transfer the question to the most appropriate agent based on its description. "
            "When transferring, do not generate any text other than the function call."
        )
        
        instruction_text = instruction_text.replace(old_transfer_text, new_transfer_text)
        
        # Modify the text of the first part
        original_instruction.parts[0].text = instruction_text
        
        # Reassign the modified instruction back to the config
        llm_request.config.system_instruction = original_instruction

        if llm_request.config.labels is None:
            llm_request.config.labels = {}
        llm_request.config.labels["application_name"] = Constants.SERVICE_NAME
        llm_request.config.labels["maa_traffic_type"] = RequestContext.get_traffic_type()

        logger.info(f"[Callback] Modified system instruction to enforce mandatory subagent transfer")
    else:
        logger.info(f"[Callback] No ADK subagent instructions detected in {agent_name}")

    return None

def create_router_agent(model_name: str, session_service=None) -> LlmAgent:
    """
    Creates the router agent with tools, including a paint agent tool that shares
    the same session service for persistent conversational context.
    
    Args:
        model_name: The model identifier (e.g., 'flash25', 'pro002')
        session_service: The session service to use (required for shared sessions)
    
    Returns:
        Configured LlmAgent instance

    Raises:
        MagicApronException: If router agent creation fails
    """
    
    try:
        if session_service is None:
            logger.warning("[RouterAgent] No session_service provided. Paint agent will not persist context!")

        # Map model name to full model identifier first
        model_name = model_name or "flash25"
        MODEL_NAME = MODEL_NAME_FLASH_025
        if model_name == "flash001":
            MODEL_NAME = MODEL_NAME_FLASH
        elif model_name == "flash002":
            MODEL_NAME = MODEL_NAME_FLASH_002
        elif model_name == "flash25":
            MODEL_NAME = MODEL_NAME_FLASH_025
        elif model_name == "pro002":
            MODEL_NAME = MODEL_NAME_PRO_002

        # Check if paint agent is enabled
        magic_paint_agent_enabled = ConfigurationManagerUtils.config_data.get(
            'services', {}
        ).get('magic-paint-agent', {}).get('enabled', False)

        # Select appropriate prompt
        agent_prompt = ROUTER_AGENT_PROMPT if magic_paint_agent_enabled else ROUTER_AGENT_PROMPT_NO_PAINT

        # Create sub-agents based on configuration
        try:
            sub_agents = [create_product_agent(model_name=model_name)]
        except Exception as e:
            raise MagicApronException(
                message=f"Failed to create product sub-agent: {str(e)}"
            )

        # Add paint agent as a subagent if enabled
        if magic_paint_agent_enabled:
            try:
                sub_agents.append(create_paint_agent())
            except Exception as e:
                raise MagicApronException(
                    message=f"Failed to create paint sub-agent: {str(e)}"
                )

        # Safe logging - handle sub-agents
        sub_agent_names = []
        for agent in sub_agents:
            if hasattr(agent, 'name'):
                sub_agent_names.append(agent.name)
            else:
                sub_agent_names.append(str(type(agent).__name__))

        logger.info(f"[RouterAgent] Creating router agent with model={MODEL_NAME}, sub_agents={sub_agent_names}")

        return LlmAgent(
            model=MODEL_NAME,
            generate_content_config=types.GenerateContentConfig(
                max_output_tokens=MAX_OUTPUT_TOKENS_FLASH,
                temperature=ZERO_TEMPERATURE,
                top_p=TOP_P,
            ),
            planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_budget=THINKING_BUDGET)), # Disable thinking
            name="router_agent",
            description="A router agent for The Home Depot AI shopping assistant app. " \
        "Its task is to route the user query to the appropriate specialized subagent based on customer inquiries.",
            instruction=agent_prompt,
            sub_agents=sub_agents,
            before_model_callback=before_model_prompt_modifier,
        )
    except MagicApronException:
        # Re-raise MagicApronException as-is
        raise
    except Exception as e:
        raise MagicApronException(
            message=f"Failed to create router agent: {str(e)}"
        )
