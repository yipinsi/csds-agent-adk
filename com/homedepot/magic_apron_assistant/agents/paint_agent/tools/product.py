# paint_agent/tools/product.py

import logging
import asyncio
from typing import List, Dict, Optional, Any

from google.adk.tools import ToolContext, FunctionTool
from google.genai.types import FunctionDeclaration

from com.homedepot.magic_apron_assistant.agents.paint_agent import (
    config,
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils.ProductUtils import (
    AsyncHttpClient
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.schemas import (
    ProductList,
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils import (
    DataUtils,
    ProductUtils,
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.tools.declarations import (
    get_paint_color_products_declaration,
    get_search_homedepot_products_declaration,
)

logger = logging.getLogger(__name__)

def update_paint_selection(
    tool_context: ToolContext, 
    brand: Optional[str] = None, 
    sheen: Optional[str] = None, 
    room_size: Optional[str] = None
) -> str:
    """
    Updates the user's project with a specific brand, sheen, or room size.
    Use this to lock in a user's choice.
    """
    if brand:
        tool_context.state['brand_name'] = brand
        return f"OK, I've set the brand to {brand}."
    if sheen:
        tool_context.state['sheen'] = sheen
        return f"Got it, sheen is now set to {sheen}."
    if room_size:
        # Convert "small", "medium", "large" to sq ft if needed
        sq_ft = {"small": 150, "medium": 300, "large": 450}.get(room_size.lower(), room_size)
        tool_context.state['room_size_sq_ft'] = sq_ft
        return f"Great, I've noted the room size."
        
    return "Please specify what you'd like to update: the brand, sheen, or room size."


async def generate_final_summary(tool_context: ToolContext) -> str:
    """
    Assembles all final selections into a complete, detailed project summary.
    Use this ONLY when the user is ready to see their final configuration or checkout.
    """
    state = tool_context.state
    required_keys = ["selected_color_info", "brand_name", "sheen", "room_size_sq_ft"]
    if not all(key in state for key in required_keys):
        missing = [key for key in required_keys if key not in state]
        return f"I can't generate the summary yet. I still need to know: {', '.join(missing)}."

    try:
        # 1. Get parent OMSID from the selected color
        parent_oms_id = state['selected_color_info']['product_id']

        # 2. Get all paint product variations (using re-integrated SuperSKU logic)
        all_variations_df = await ProductUtils.get_paint_variations(parent_oms_id)
        
        # 3. Filter for the user's specific choices
        final_choice_df = all_variations_df[
            (all_variations_df['brand'] == state['brand_name']) &
            (all_variations_df['sheen'] == state['sheen'])
        ]
        
        # 4. Fetch live prices and details for the available containers
        container_oms_ids = final_choice_df['product_id'].tolist()
        available_containers = await ProductUtils.get_products_information(container_oms_ids, state['storeId'], state.get('deliveryZip', '30339')) # Use user's zip code, fallback to 30339
        
        # 5. Fetch brand/sheen descriptions and tool recommendations
        brand_details = DataUtils.get_brand_details(state['brand_name'])
        sheen_details = DataUtils.get_sheen_details(state['sheen'])
        recommended_tools = await ProductUtils.get_tool_recommendations(parent_oms_id, state['storeId']) 

        # 6. Assemble the final, complex JSON object
        summary_object = {
            "title": "Your Custom Paint Project",
            "paintMatch": {
                "brands": [brand_details],
                "finishes": [sheen_details],
                "availableContainers": available_containers,
                "roomSize": state['room_size_sq_ft'],
            },
            "essentialsProducts": recommended_tools
        }

        # 7. Save the object to state and signal the UI
        tool_context.state['final_summary'] = summary_object

        return "I've prepared your final project summary. Here are all the details."

    except Exception as e:
        logger.error(f"Failed to generate summary: {e}")
        return "I'm sorry, I ran into an issue creating your summary. Let's try again."

async def search_homedepot_products(tool_context: ToolContext, search_query: str) -> List[Dict[str, Any]]:
    logger.info(f"Executing LIVE tool 'search_homedepot_products' for query: '{search_query}'")
    store_id = tool_context.state.get("storeId", "121")
    delivery_zip = tool_context.state.get("deliveryZip", "30339")
    
    search_payload = {
        "channel": "desktop", "keyword": search_query, "storeId": store_id,
        "deliveryZip": delivery_zip, "skipRedirect": False, "pageSize": 5
    }
    
    try:
        response = await AsyncHttpClient.fetch_data(config.SEARCH_RETRIEVAL_URL, search_payload, {})
        data = response.json()
        
        item_ids = [item["itemId"] for item in data.get("itemIds", [])]
        if not item_ids:
            return [{"info": f"No products found for '{search_query}'."}]

        products_with_details = await ProductUtils.get_products_information(item_ids, store_id, delivery_zip)
        
        product_list = ProductList(name=f"Search Results for '{search_query}'", products=products_with_details)
        if 'product_lists' not in tool_context.state:
            tool_context.state['product_lists'] = []
        tool_context.state['product_lists'].append(product_list.model_dump()) # Use model_dump() for state
        tool_context.state['new_product_lists_flag'] = True  # Signal to include in response (once)

        return products_with_details

    except Exception as e:
        logger.error(f"Error in search_homedepot_products tool: {e}", exc_info=True)
        return [{"error": "There was a problem searching for products."}]

async def get_paint_color_products(
    tool_context: ToolContext,
    paint_color_name: str,
    brand: Optional[str] = None,
    sheen: Optional[str] = None,
    container_size: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Get paint color products for a specific paint color name using the async SuperSKU API.
    """
    logger.info(
        f"Executing tool 'get_paint_color_products' with arguments: "
        f"paint_color_name='{paint_color_name}', brand='{brand}', "
        f"sheen='{sheen}', container_size='{container_size}'"
    )
    paint_catalog_df = DataUtils.BigQueryData.paint_catalog_df
    if paint_catalog_df.empty:
        return [{"error": "Paint catalog is currently unavailable."}]
    
    color_match = paint_catalog_df[paint_catalog_df["color_name"].str.lower() == paint_color_name.lower()]
    if color_match.empty:
        return [{"error": f"No products found for the color '{paint_color_name}'"}]
    
    parent_oms_id = color_match["product_id"].iloc[0]
    
    try:
        paint_variations_df = await ProductUtils.get_paint_variations(parent_oms_id)
        print("*"*50)
        print(paint_variations_df.head().to_string())
        print("*"*50)
        logger.info(f"Available variations for Parent OMS ID {parent_oms_id}:\n{paint_variations_df.to_string()}")
        
        if paint_variations_df.empty:
            return [{"error": f"No product variations found for '{paint_color_name}'"}]
        
        filtered_df = paint_variations_df.copy()
        
        if brand:
            filtered_df = filtered_df[filtered_df["brand"].str.lower().str.contains(brand.lower(), na=False)]
        
        if sheen:
            filtered_df = filtered_df[filtered_df["sheen"].str.lower() == sheen.lower()]
            
        if container_size:
            filtered_df = filtered_df[filtered_df["container_size"].str.lower() == container_size.lower()]
        
        if filtered_df.empty:
            filters = []
            if brand: filters.append(f"brand={brand}")
            if sheen: filters.append(f"sheen={sheen}")
            if container_size: filters.append(f"container_size={container_size}")
            
            filter_text = f" with filters: {', '.join(filters)}" if filters else ""
            return [{"error": f"No products found for '{paint_color_name}'{filter_text}"}]
        
        products_list = filtered_df.to_dict('records')
        
        store_id = tool_context.state.get("storeId", "121")
        delivery_zip = tool_context.state.get("deliveryZip", "30339")
        
        product_ids = [str(product["product_id"]) for product in products_list[:10]]
        enriched_products = await ProductUtils.get_products_information(product_ids, store_id, delivery_zip)
        logger.info(f"Enriched product information retrieved for {len(enriched_products)} products")
        # Only use enriched products for the ProductList (they have required omsId field)
        if enriched_products:
            # Add to product_lists in state using only enriched products
            product_list = ProductList(name=f"Paint Products for '{paint_color_name}'", products=enriched_products)
            if 'product_lists' not in tool_context.state:
                tool_context.state['product_lists'] = []
            tool_context.state['product_lists'].append(product_list.model_dump())
            tool_context.state['new_product_lists_flag'] = True  # Signal to include in response (once)
            
            # Update products_list with enriched data for return value
            for product in products_list:
                matching_enriched = next(
                    (p for p in enriched_products if p["omsId"] == str(product["product_id"])), 
                    None
                )
                if matching_enriched:
                    product.update(matching_enriched)
        
        logger.info(f"Found {len(products_list)} paint products for '{paint_color_name}'")
        return products_list
        
    except Exception as e:
        logger.error(f"Error fetching paint color products for '{paint_color_name}': {e}", exc_info=True)
        return [{"error": f"Unable to fetch products for '{paint_color_name}'. Please try again."}]
    
class GetPaintColorProductsTool(FunctionTool):
    """A custom FunctionTool to override schema generation for get_paint_color_products."""
    def __init__(self):
        super().__init__(func=get_paint_color_products)

    def _get_declaration(self) -> Optional[FunctionDeclaration]:
        return get_paint_color_products_declaration()

get_paint_color_products_tool = GetPaintColorProductsTool()


class SearchHomeDepotProductsTool(FunctionTool):
    """Custom FunctionTool for search_homedepot_products with explicit declaration."""
    def __init__(self):
        super().__init__(func=search_homedepot_products)

    def _get_declaration(self) -> Optional[FunctionDeclaration]:
        return get_search_homedepot_products_declaration()

search_homedepot_products_tool = SearchHomeDepotProductsTool()
