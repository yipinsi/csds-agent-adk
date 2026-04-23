import logging
import re
from typing import Optional
from google.adk.tools import ToolContext, FunctionTool

from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.agents.product_agent.utils import GenericUtils
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgentPrompts import (
    THD_RETURN_POLICY,
    MAJOR_APPLIANCE_RETURN_POLICY,
    CONTEXTUALIZED_INSTRUCTIONS_PROMPT,
)
from com.homedepot.magic_apron_assistant.external_services.rest.grounding.MerchInformationRetrieverService import (
    MerchInformationRetrieverService,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import (
    RehubConfigOrchestrator,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.PolicyDataManager import (
    PolicyDataManager,
)
from com.homedepot.magic_apron_assistant.constants.PolicyTopics import POLICY_TOPICS
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch

logger = logging.getLogger(__name__)

# Parity constants with develop_reactagentsv2 implementation
RETURN_AND_REFUND_POLICY_TOPIC = "return_and_refund_policy"
NON_RETURNABLE = "Non-Returnable"


async def _post_process_single_parent_chunk(parent_chunk_data: dict) -> str:
    texts = []
    context_str = parent_chunk_data.get("context", "")
    pattern = r"\|\| Text:(.*?)(?=Context:|\|\| Text:|$)"
    matches = re.findall(pattern, context_str, flags=re.DOTALL)

    for match in matches:
        cleaned = match.strip().replace("\n", " ")
        if cleaned:
            texts.append(cleaned)

    combined_text = "\n".join(texts)
    combined_text = re.sub(r"\s+", " ", combined_text).strip()
    return combined_text


async def _concat_parent_chunks(data: dict) -> str:
    """Extract and normalize parent chunk text."""
    try:
        texts = []
        for parent_chunk_id in sorted(data.get("parent_chunks", {})):
            chunk = data.get("parent_chunks", {}).get(parent_chunk_id, "")
            processed_text = await _post_process_single_parent_chunk(chunk)
            if processed_text:
                texts.append(processed_text)

        combined_text = "\n".join(texts)
        combined_text = re.sub(r"\s+", " ", combined_text).strip()
        return combined_text
    except Exception as e:
        logger.error(f"Error in processing chunk data: {str(e)}", exc_info=True)
        raise e


async def get_policy_and_customer_service_info(
    tool_context: ToolContext,
    store_zip: str,
    store_id: str,
    question: str,
    question_topic: POLICY_TOPICS,
    item_id: Optional[str] = None,
) -> str:
    """
    Retrieves policy details and relevant context from the knowledge base for various Home Depot policies
    and customer service topics.

    The knowledge base includes:
    - Return and refund policy
    - Military discount and exchange policy
    - Tool, truck, and equipment rental policy
    - Credit cards and gift cards
    - Delivery and store pickup
    - Pro services and contractor supply
    - Protection plans
    - And other customer service information and URLs to Home Depot online resources

    This tool provides two levels of policy detail for return policy:
    1. **General Return Policy** (when item_id is not provided): Returns Home Depot's standard return policy
       covering eligibility, procedures, refund timelines, and general conditions.
    2. **Item-Specific Return Policy** (when item_id is provided): Returns the specific return policy for
       that product, which may differ from the general policy (e.g., major appliances).

    **When to Use This Tool:**
    - Customer asks about any Home Depot policy (returns, military discount, rentals, etc.)
    - Customer has questions about customer service topics
    - Customer wants to know specific policy details or procedures
    - Customer needs URLs or links to Home Depot resources

    Args:
        tool_context (ToolContext): The ADK tool context for state management
        store_zip (str): The ZIP code of the store or user location
        store_id (str): The ID of the store to check policy options

        question (str): The user's question to retrieve relevant policy context.
        question_topic (POLICY_TOPICS): The policy topic to retrieve. Must be one of the valid
                                        policy topics defined in POLICY_TOPICS.
                                        Defaults to "return_and_refund_policy".
        item_id (str, optional): The product item ID to retrieve item-specific return policy.
                                 If None or not provided, returns general policy.

    Returns:
        str: Contextualized instructions containing policy details and relevant context

    Examples:
        >>> await get_policy_and_customer_service_info(tool_context, "30301", "1234", item_id="567890",
        ...     question="Can I return this item?", question_topic="return_and_refund_policy")
        >>> await get_policy_and_customer_service_info(tool_context, "30301", "1234",
        ...     question="How do I rent a truck?", question_topic="tool_truck_van_and_equipment_rentals")
    """

    try:

        # Log the request
        logger.info(f">>>>> Policy Topic: `{question_topic}` — Question: {question}")

        # Normalize IDs to string for downstream services
        item_id_str = str(item_id) if item_id is not None else None
        store_id_str = str(store_id) if store_id is not None else None
        store_zip_str = str(store_zip) if store_zip is not None else None

        # Log the request
        logger.info(
            f"[policy_and_customer_service_info] Fetching return policy for OMS_ID: {item_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}"
        )

        tool_context.state["intent"].append(
            Constants.INTENT_POLICY_AND_CUSTOMER_SERVICE_INFO
        )

        policy_and_customer_service_topics = (
            await PolicyDataManager.get_policy_data_from_redis()
        )
        webpages_metadata = await PolicyDataManager.get_webpages_metadata_from_redis()
        topic_data = policy_and_customer_service_topics.get(question_topic, {})
        context = {
            "Additional Instructions": "".join(
                topic_data.get("additional_instructions", [])
            )
        }
        reference_ids = [ref["id"] for ref in topic_data.get("references", [])]

        # Special handling for return policy to add product-specific returnability
        if (
            (question_topic == RETURN_AND_REFUND_POLICY_TOPIC)
            and (item_id)
            and (item_id != "None")
        ):
            # 1) Appliance check
            appliance_info = await GenericUtils.is_major_appliance(item_id)
            if appliance_info:
                appliance_flag, product_label, store_sku, _, _, _ = appliance_info
            else:
                logger.info(
                    f"No appliance info found or hidden item for OMS_ID: {item_id}"
                )
                return "This item is currently unavailable"

            # 2) Item-level returnability
            logger.info(
                f"Fetching return policy for OMS_ID: {item_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}"
            )
            returnable = await GenericUtils.get_item_returnability(
                item_id, store_id, store_zip
            )
            # Major Appliances has a different return policy to follow
            if (appliance_flag) and (returnable == NON_RETURNABLE):
                question = f"Major Appliance Return Policy: {question}"
            context["Additional Instructions"] = (
                context["Additional Instructions"]
                .replace("{oms_id}", str(item_id))
                .replace("{returnable}", returnable)
            )

        # Retrieve relevant reference documents
        try:
            # TODO: Remove the dictionary structure if unnecessary and replace/remove the feature switch
            if await RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.MERCH_INFORMATION_VECTORSTORE_POLICY_ENABLED
            ):
                retrieved_context = (
                    await MerchInformationRetrieverService.get_information_documents(
                        query=question, doc_ids=reference_ids, doc_type="policy"
                    )
                )
                # Cleaning and concatenating parent chunks
                processed_context = await _concat_parent_chunks(retrieved_context)
            else:
                processed_context = "Document retrieval feature is disabled."

        except Exception as e:
            logger.error(
                f"Error during document retrieval and processing: {str(e)}",
                exc_info=True,
            )
            processed_context = "No relevant context found."

        logger.info(
            f"Policy retrieval completed - Query: {question}, Doc IDs: {reference_ids}, Doc Type: policy"
        )
        context["Reference"] = processed_context

        # Add reference URLs if available
        reference_urls = []
        for reference_id in reference_ids:
            if reference_id in webpages_metadata:
                reference_urls.append(
                    f"[{webpages_metadata[reference_id]['name']}]({webpages_metadata[reference_id]['url']})"
                )
            else:
                logger.info(
                    f"Reference ID {reference_id} not found in WEBPAGES_METADATA."
                )
        context["URLs"] = reference_urls

        contextualized_instructions = CONTEXTUALIZED_INSTRUCTIONS_PROMPT

        contextualized_instructions = contextualized_instructions.replace(
            "<CONTEXT_PLACEHOLDER>", str(context)
        )
        contextualized_instructions = contextualized_instructions.replace(
            "<QUESTION_PLACEHOLDER>", str(question)
        )

        return contextualized_instructions

    except Exception as e:
        logger.error(
            f"Error in Product Agent Tool: get_policy_and_customer_service_info. Error fetching context for {question_topic}: {str(e)}",
            exc_info=True,
        )
        return "Error : Failed to retrieve policy instructions and context."
