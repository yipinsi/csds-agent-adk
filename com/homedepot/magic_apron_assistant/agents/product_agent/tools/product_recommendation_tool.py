import json
import logging
from typing import Dict, List, Any

from google.adk.tools import ToolContext, FunctionTool

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.processors.PIPDetailsProcessor import (
    PIPDetailsProcessor,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.utils import (
    ProductFindabilityUtils,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import (
    DataFormatUtils,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.utils.MarkdownFormatUtils import format_rec_catalog


logger = logging.getLogger(__name__)


async def get_similar_alternative_products(
    tool_context: ToolContext,
    store_id: str,
    store_zip: str,
    item_id: str,
) -> str:
    """
    Retrieves alternative, similar, or premium product recommendations for a given product.
    
    Returns recommendations from multiple sources: visually similar products, feature-based alternatives,
    frequently bought together items, and product collections.
    
    **When to Use:**
    - "Can you suggest similar products?"
    - "What are alternatives to this item?"
    - "Show me comparable options"
    - "Are there similar products in a different price range?"
    
    **If No Results:**
    Immediately call `get_product_search` with an appropriate search term. Do NOT ask permission.
    Example: If no alternatives found for "DeWalt drill", search for "cordless drill" directly.
    
    Args:
        store_id (str): The store ID for localized recommendations
        store_zip (str): The store zip code for localized recommendations
        item_id (str): The product ID to find alternatives for
        
    Returns:
        str: Markdown-formatted catalog of recommended products, or None if no recommendations found
        
    Example:
        >>> get_similar_alternative_products(store_id="123", store_zip="90210", item_id="123456789")
    """
    try:
        tool_context.state["intent"].append(Constants.INTENT_REC)

        logger.info(f"[get_similar_alternative_products] Finding alternatives for item_id: {item_id}, Store: {store_id}")

        recs_catalog = await PIPDetailsProcessor.get_recommendations(
            item_id, store_id, store_zip
        )

        if not recs_catalog or not isinstance(recs_catalog, dict):
            logger.info(f"[get_similar_alternative_products] No similar alternative recommendations found for item_id {item_id}")
            return None

        # Filter for alternative/similar recommendation types
        ls_alternative_recs_apis = [
            "visuallysimilar_1_0",
            "pip_alternatives",
            "featureBasedRecommendations",
            "fbt_test",
            "irgcollection",
            "battery_collection",
        ]

        recs_catalog_filtered = {
            k: recs_catalog[k] for k in ls_alternative_recs_apis if k in recs_catalog
        }

        logger.info(f"[get_similar_alternative_products] Alternative recs modules found: {list(recs_catalog_filtered.keys())}")

        recs_catalog_transformated = DataFormatUtils.transform_products_for_llm(
            recs_catalog_filtered
        )
        recs_catalog_md = await format_rec_catalog(recs_catalog_transformated)

        tool_context.state['search_results'] = recs_catalog_md

        return recs_catalog_md
    except Exception as e:
        logger.error(f"Error in Product Agent Tool: get_similar_alternative_products. Error: {str(e)}", exc_info=True)
        return "An error occurred while fetching similar alternative products. Please try again later."


async def get_complementary_accessory_products(
    tool_context: ToolContext,
    store_id: str,
    store_zip: str,
    item_id: str
) -> str:
    """
    Retrieves complementary products and accessories for a given product.
    
    Returns accessories, frequently bought together items, product packages and bundles, and complementary collections.
    
    **When to Use:**
    - "What accessories go with this?"
    - "What do I need to complete this project?"
    - "Items frequently bought together with this?"
    - "Show me add-ons for this product"
    - "What else do I need to buy?"
    
    **If No Results:**
    Immediately call `get_product_search` with an appropriate search term. Do NOT ask permission.
    Example: If no accessories found for "drill", search for "drill bits" or "drill accessories" directly.
    
    Args:
        store_id (str): The store ID for localized recommendations
        store_zip (str): The store zip code for localized recommendations
        item_id (str): The product ID to find accessories/complements for
        
    Returns:
        str: Markdown-formatted catalog of recommended products, or None if no recommendations found
        
    Example:
        >>> get_complementary_accessory_products(store_id="123", store_zip="90210", item_id="123456789")
    """
    try:
        logger.info(f"[get_complementary_accessory_products] Finding accessories for item_id: {item_id}, Store: {store_id}")

        tool_context.state["intent"].append(Constants.INTENT_REC)

        recs_catalog = await PIPDetailsProcessor.get_recommendations(
            item_id, store_id, store_zip
        )

        if not recs_catalog or not isinstance(recs_catalog, dict):
            logger.info(f"[get_complementary_accessory_products] No complementary accessory recommendations found for item_id {item_id}")
            return None

        # Filter for complementary/accessory recommendation types
        ls_complementary_recs_apis = [
            "irgaccessories",
            "fbt_test",
            "irgcollection",
            "pipcollection",
            "packages",
            "battery_collection",
        ]

        recs_catalog_filtered = {
            k: recs_catalog[k] for k in ls_complementary_recs_apis if k in recs_catalog
        }

        logger.info(f"[get_complementary_accessory_products] Complementary recs modules found: {list(recs_catalog_filtered.keys())}")

        recs_catalog_transformated = DataFormatUtils.transform_products_for_llm(
            recs_catalog_filtered
        )
        recs_catalog_md = await format_rec_catalog(recs_catalog_transformated)

        tool_context.state['search_results'] = recs_catalog_md

        return recs_catalog_md
    except Exception as e:
        logger.error(f"Error in Product Agent Tool: get_complementary_accessory_products. Error: {str(e)}", exc_info=True)
        return "An error occurred while fetching complementary accessory products. Please try again later."
