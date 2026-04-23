# paint_agent/tools/shopping_list.py

import logging
from typing import List, Dict
from google.adk.tools import ToolContext

logger = logging.getLogger(__name__)

def add_to_shopping_list(tool_context: ToolContext, product_id: str, product_name: str) -> str:
    logger.info(f"Executing tool 'add_to_shopping_list' for product: {product_id}")
    if 'shopping_list' not in tool_context.state:
        tool_context.state['shopping_list'] = []
    
    if any(item['product_id'] == product_id for item in tool_context.state['shopping_list']):
        return f"'{product_name}' is already in your shopping list."
        
    tool_context.state['shopping_list'].append({
        'product_id': product_id,
        'product_name': product_name
    })
    return f"OK, I've added '{product_name}' to your shopping list."

def get_shopping_list(tool_context: ToolContext) -> List[Dict[str, str]]:
    logger.info("Executing tool 'get_shopping_list'")
    shopping_list = tool_context.state.get('shopping_list', [])
    if not shopping_list:
        return [{"info": "Your shopping list is currently empty."}]
    return shopping_list
