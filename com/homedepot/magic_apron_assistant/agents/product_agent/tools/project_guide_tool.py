import json
import logging
from typing import Optional

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest
from google.adk.planners import BuiltInPlanner
from google.adk.tools import google_search
from google.genai import types

from com.homedepot.magic_apron_assistant.agents.common.configs import (
    MODEL_NAME_FLASH_025,
    ZERO_TEMPERATURE,
    MAX_OUTPUT_TOKENS_FLASH,
    TOP_P,
    THINKING_BUDGET,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgentPrompts import PROJECT_GUIDE_PROMPT
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.external_services.rest.grounding.MerchInformationRetrieverService import (
    MerchInformationRetrieverService,
)
from com.homedepot.magic_apron_assistant.external_services.rest.nonproduct.NonProductRetrieverService import (
    NonProductRetrieverService
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext

logger = logging.getLogger(__name__)


async def project_guide_before_agent_callback(callback_context: CallbackContext) -> Optional[types.Content]:
    """
    Before agent callback for project guide agent.
    Fetches product PDF details and stores in state for the instruction template.
    """
    current_state = callback_context.state
    user_content = callback_context.user_content

    # NOTE: In-place list modifications (like .append()) don't trigger state delta tracking.
    # We must reassign the entire list to properly propagate changes back to the parent agent.
    intent_list = current_state.get("intent", [])
    intent_list.append(Constants.INTENT_GUIDE)
    current_state["intent"] = intent_list  # Reassign to trigger delta tracking

    # Extract user question from content
    user_question = ""
    if user_content and hasattr(user_content, 'parts') and user_content.parts:
        user_question = user_content.parts[0].text or ""
    
    # Get item_id from state (passed from parent product agent)
    item_id = current_state['item_id'] if 'item_id' in current_state else None
    
    if not user_question:
        logger.warning("[ProjectGuideAgent] No user question found in callback")
        return None
    
    logger.info(f"[ProjectGuideAgent] Processing question: {user_question}, item_id: {item_id}")
    
    try:
        # Fetch product PDF details
        pdf_results = await get_product_pdf_details(item_id=item_id, question=user_question)

        # Fetch home services grounding chunks
        home_services_chunks = ""
        try:
            home_services_result = await MerchInformationRetrieverService.get_home_services_vector_store_details(
                question=user_question
            )
            if home_services_result:
                if isinstance(home_services_result, str):
                    home_services_chunks = home_services_result
                else:
                    home_services_chunks = json.dumps(home_services_result, ensure_ascii=False)
        except Exception as hs_err:
            logger.error(f"[ProjectGuideAgent] Error fetching home services chunks: {hs_err}", exc_info=True)
            home_services_chunks = ""
        
        # Store PDF content in state for the instruction template to access
        if pdf_results:
            logger.info(f"[ProjectGuideAgent] Found PDF content for item {item_id}")
            callback_context.state['product_pdf_chunks'] = pdf_results
        else:
            logger.info(f"[ProjectGuideAgent] No PDF content found, will use Google Search grounding")
            callback_context.state['product_pdf_chunks'] = ""

        # Store home services chunks for the template
        callback_context.state['home_services_chunks'] = home_services_chunks
        
        # Store the question in state as well
        callback_context.state['question'] = user_question

        # Return None to let the agent proceed normally
        # The instruction template will access product_pdf_chunks and question from state
        return None
            
    except Exception as e:
        logger.error(f"Error in Product Agent Tool: ProjectGuideAgent. Error in before_agent_callback: {e}", exc_info=True)
        # Set empty PDF chunks on error
        callback_context.state['product_pdf_chunks'] = ""
        callback_context.state['question'] = user_question
        return None


async def get_product_pdf_details(item_id: str, question: str) -> str:
    """
    Fetches product PDF manual content from vector store for the given item.
    
    Args:
        item_id (str): The product OMS ID
        question (str): User question for semantic search in PDFs
        
    Returns:
        str: Concatenated PDF content chunks, or empty string if not found
    """
    try:
        if not item_id:
            return ""
            
        oms_id = str(item_id)
        logger.info(f"[ProjectGuideAgent] Fetching product PDF details for OMS_ID: {oms_id}")

        # Check if PDF vector store is enabled
        if not await RehubConfigOrchestrator.is_feature_switch_enabled(
            FeatureSwitch.NON_PRODUCT_VECTORSTORE_PDF_ENABLED
        ):
            logger.info("[ProjectGuideAgent] PDF vector store is disabled")
            return ""

        # Retrieve PDF content from vector store
        pdf_vector_store_result = await NonProductRetrieverService.retrieve_non_products(
            query=question, 
            omsids=[oms_id], 
            doc_type="pdf"
        )

        # Extract and concatenate PDF chunks
        pdf_content_context_chunks = ""
        if pdf_vector_store_result:
            pdf_parent_chunks = pdf_vector_store_result.get("parent_chunks", {})
            if pdf_parent_chunks:
                for chunk_id, chunk_value in pdf_parent_chunks.items():
                    if isinstance(chunk_value, dict):
                        pdf_content = chunk_value.get("context", "")
                        pdf_content_context_chunks += pdf_content

        return pdf_content_context_chunks

    except Exception as e:
        logger.error(f"Error in Product Agent Tool: ProjectGuideAgent. Error: {str(e)}", exc_info=True)
        return ""

def project_guide_before_model_callback(llm_request: LlmRequest):
    llm_request.config = llm_request.config or types.GenerateContentConfig()
    if llm_request.config.labels is None:
        llm_request.config.labels = {}
    llm_request.config.labels["application_name"] = Constants.SERVICE_NAME
    llm_request.config.labels["maa_traffic_type"] = RequestContext.get_traffic_type()


def create_project_guide_agent() -> LlmAgent:
    """
    Creates a specialized ADK agent for generating project guides.
    Uses Google Search grounding when PDF content is not available.
    Includes a before_agent_callback to fetch and inject PDF content into state.
    
    The instruction template uses {product_pdf_chunks} and {question} from state.
    """
    return LlmAgent(
        model=MODEL_NAME_FLASH_025,
        generate_content_config=types.GenerateContentConfig(
            max_output_tokens=MAX_OUTPUT_TOKENS_FLASH,
            temperature=ZERO_TEMPERATURE,
            top_p=TOP_P,
        ),
        planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_budget=THINKING_BUDGET)),
        name="get_project_guide",
        description="""
    Generates detailed step-by-step DIY project guides or installation instructions for home improvement tasks.
    
    This tool creates comprehensive installation guides using product manuals and product information grounding. The guide includes hyperlinked tools and materials from The Home Depot, formatted as clear numbered steps.
    
    **When to Use This Tool:**
    - Customer asks "How do I install/replace/fix [something]?"
    - Questions about DIY installation steps or procedures
    - Requests for project guidance or how-to questions
    - Questions starting with "How to", "How can I", "Guide me through"
    
    **Example DIY Questions:**
    - "Can you guide me through installing a bathroom vanity?"
    - "Can you explain how to install laminate flooring?"
    - "How to divert water line for new refrigerator installation?"
    
    **DO NOT Use This Tool For:**
    - Questions about Home Depot providing professional installation services
    - Questions like "Can you install this?" or "Does Home Depot install?" (those are service inquiries, not DIY requests)
        """,
        instruction=PROJECT_GUIDE_PROMPT,  # Template uses {product_pdf_chunks} and {question} from state
        tools=[google_search],  # Enable Google Search grounding
        before_agent_callback=project_guide_before_agent_callback,  # Fetches PDF and populates state
        before_model_callback=project_guide_before_model_callback
    )