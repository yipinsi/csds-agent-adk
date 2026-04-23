# paint_agent/tools/color_catalog.py

import asyncio
import logging
import math
from typing import List, Dict, Any, Optional, Tuple
import pandas as pd
from google.adk.tools import ToolContext, FunctionTool
from google.genai.types import FunctionDeclaration
from com.homedepot.magic_apron_assistant.agents.paint_agent.schemas import RecommendedColor
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils import DataUtils
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils.ProductUtils import get_paint_variations
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils.ColorFormatUtils import to_native
from com.homedepot.magic_apron_assistant.agents.paint_agent.tools.declarations import (
    get_paint_color_catalog_declaration,
)
logger = logging.getLogger(__name__)


def _parse_catalog_rgb(rgb_string: str) -> Optional[Tuple[int, int, int]]:
    """
    Parse RGB string from catalog format 'r:g:b' to tuple (r, g, b).
    
    Args:
        rgb_string: Color in format "255:128:64"
        
    Returns:
        Tuple of (r, g, b) integers, or None if parsing fails
    """
    if not rgb_string:
        return None
    try:
        parts = rgb_string.split(':')
        if len(parts) == 3:
            return (int(parts[0]), int(parts[1]), int(parts[2]))
    except (ValueError, AttributeError):
        pass
    return None


def _calculate_color_distance(rgb1: Tuple[int, int, int], rgb2: Tuple[int, int, int]) -> float:
    """
    Calculate Euclidean distance between two RGB colors.
    
    Args:
        rgb1: First color as (r, g, b) tuple
        rgb2: Second color as (r, g, b) tuple
        
    Returns:
        Euclidean distance between the two colors
    """
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(rgb1, rgb2)))


def _diversify_rgbs_from_existing(
    estimated_rgbs: List[Dict[str, int]], 
    existing_colors: List[Dict[str, Any]],
    min_distance: float = 40.0
) -> List[Dict[str, int]]:
    """
    Check if estimated RGBs are too similar to existing recommended colors.
    If so, shift them to get different results.
    
    Args:
        estimated_rgbs: List of RGB dicts from LLM
        existing_colors: List of existing recommended colors with 'rgb' field
        min_distance: Minimum RGB distance to consider "different enough"
        
    Returns:
        Modified list of RGB dicts with diversified values
    """
    if not existing_colors:
        return estimated_rgbs
    
    # Parse existing color RGBs
    existing_rgbs = []
    for color in existing_colors:
        rgb_str = color.get('rgb', '')  # Format: "rgb(201, 63, 56)"
        if rgb_str and rgb_str.startswith('rgb('):
            try:
                inner = rgb_str[4:-1]  # Remove "rgb(" and ")"
                parts = [int(p.strip()) for p in inner.split(',')]
                if len(parts) == 3:
                    existing_rgbs.append(tuple(parts))
            except (ValueError, IndexError):
                pass
    
    if not existing_rgbs:
        return estimated_rgbs
    
    # Check each estimated RGB against existing ones
    diversified = []
    needs_diversification = False
    
    for rgb_dict in estimated_rgbs:
        est_rgb = (rgb_dict.get('r', 128), rgb_dict.get('g', 128), rgb_dict.get('b', 128))
        
        # Check if this RGB is too close to any existing color
        too_close = any(
            _calculate_color_distance(est_rgb, existing) < min_distance 
            for existing in existing_rgbs
        )
        
        if too_close:
            needs_diversification = True
    
    if not needs_diversification:
        return estimated_rgbs
    
    logger.info(f"Diversifying RGBs - estimated are too close to {len(existing_rgbs)} existing colors")
    
    # Generate diversified RGBs by shifting hue significantly
    # Strategy: rotate through different hue ranges
    hue_shifts = [
        (60, 30, -20),    # Shift toward orange/yellow
        (-40, 60, 30),    # Shift toward cyan/teal  
        (30, -40, 60),    # Shift toward purple/magenta
        (-60, -30, 40),   # Shift toward blue
        (40, 60, -40),    # Shift toward lime/green
    ]
    
    for i, rgb_dict in enumerate(estimated_rgbs):
        shift = hue_shifts[i % len(hue_shifts)]
        new_rgb = {
            'r': max(0, min(255, rgb_dict.get('r', 128) + shift[0])),
            'g': max(0, min(255, rgb_dict.get('g', 128) + shift[1])),
            'b': max(0, min(255, rgb_dict.get('b', 128) + shift[2])),
        }
        diversified.append(new_rgb)
        logger.info(f"Diversified RGB[{i}]: ({rgb_dict.get('r')},{rgb_dict.get('g')},{rgb_dict.get('b')}) -> ({new_rgb['r']},{new_rgb['g']},{new_rgb['b']})")
    
    return diversified


def _find_k_nearest_colors(
    df: pd.DataFrame, 
    target_rgb: Tuple[int, int, int], 
    color_family: Optional[str] = None, 
    k: int = 5
) -> pd.DataFrame:
    """
    Find k nearest colors in the catalog using Euclidean distance in RGB space.
    
    Args:
        df: Paint catalog DataFrame with 'color_rgb' column in 'r:g:b' format
        target_rgb: Target color as (r, g, b) tuple
        color_family: Optional color family to filter results (e.g., 'blue', 'green')
        k: Number of nearest colors to return
        
    Returns:
        DataFrame with the k nearest colors, sorted by distance (closest first)
    """
    if df.empty:
        return df
    
    # Filter by color family if specified
    working_df = df.copy()
    if color_family:
        family_mask = working_df['color_family'].str.lower().str.contains(
            color_family.lower(), na=False
        )
        filtered_df = working_df[family_mask]
        
        # If filter returns too few results, fall back to unfiltered
        if len(filtered_df) >= k:
            working_df = filtered_df
            logger.info(f"Filtered to {len(working_df)} colors in family '{color_family}'")
        else:
            logger.warning(
                f"Color family '{color_family}' has only {len(filtered_df)} colors, "
                f"using full catalog instead"
            )
    
    # Calculate distances for all colors
    distances = []
    for idx, row in working_df.iterrows():
        catalog_rgb = _parse_catalog_rgb(to_native(row.get('color_rgb', '')))
        if catalog_rgb:
            distance = _calculate_color_distance(target_rgb, catalog_rgb)
            distances.append((idx, distance))
        else:
            # Assign max distance to colors without valid RGB
            distances.append((idx, float('inf')))
    
    # Sort by distance and get top k indices
    distances.sort(key=lambda x: x[1])
    top_k_indices = [idx for idx, _ in distances[:k]]
    
    # Log the distances for debugging
    logger.debug(f"Top {k} color distances: {[(idx, dist) for idx, dist in distances[:k]]}")
    
    return working_df.loc[top_k_indices]


async def _get_brand_sheen_from_supersku(product_id: str) -> Dict[str, str]:
    """
    Calls the SuperSKU API to get the actual brand line and sheen for a product.
    Returns dict with 'brand' and 'sheen' keys.
    """
    if not product_id:
        return {"brand": None, "sheen": None}
    
    try:
        variations_df = await get_paint_variations(str(product_id))
        
        if variations_df.empty:
            logger.debug(f"No variations found for product_id {product_id}")
            return {"brand": None, "sheen": None}
        
        # Get the first variant's brand and sheen, converting numpy types
        first_variant = variations_df.iloc[0]
        return {
            "brand": to_native(first_variant.get('brand')),  # e.g., "BEHR PREMIUM PLUS"
            "sheen": to_native(first_variant.get('sheen')),  # e.g., "Satin"
        }
    except Exception as e:
        logger.warning(f"Failed to get brand/sheen from SuperSKU for {product_id}: {e}")
        return {"brand": None, "sheen": None}


async def get_paint_color_catalog(
    tool_context: ToolContext, 
    estimated_rgbs: List[Dict[str, int]],
    color_family: Optional[str] = None,
    k: int = None
) -> List[Dict[str, str]]:
    """
    Find paint colors by RGB similarity using K-Nearest Neighbors.
    
    Supports two modes:
    1. Single RGB: Find k nearest colors to the provided RGB estimate
    2. Multiple RGBs: Find the 1 nearest color to each RGB (for characteristic-based queries)
    
    Args:
        tool_context: ADK tool context for state management
        estimated_rgbs: List of RGB estimates, each with 'r', 'g', 'b' keys
        color_family: Optional color family filter (e.g., 'blue', 'green')
        k: Number of colors per RGB (default: 5 for single RGB, 1 for multiple)
    """
    df = DataUtils.BigQueryData.paint_catalog_df
    if df.empty: 
        logger.warning("Paint catalog empty")
        return [{"error": "Paint catalog unavailable."}]

    # Check if estimated RGBs are too similar to existing recommendations
    # This handles the case where LLM copies existing RGBs when user asks for "other colors"
    existing_colors = tool_context.state.get("recommended_colors", [])
    if existing_colors:
        estimated_rgbs = _diversify_rgbs_from_existing(estimated_rgbs, existing_colors)

    # Determine mode based on number of RGB estimates
    is_multi_rgb = len(estimated_rgbs) > 1
    
    # Default k: 1 per RGB for multi-RGB (characteristic) queries, 5 for single RGB
    if k is None:
        k = 1 if is_multi_rgb else 5
    k = max(1, min(k, 10))
    
    logger.info(f"get_paint_color_catalog: rgbs={len(estimated_rgbs)}, family={color_family}, k={k}, multi_mode={is_multi_rgb}")
    
    # Collect results from all RGB estimates
    all_results = []
    seen_colors = set()  # Avoid duplicates across RGB estimates
    
    for rgb_dict in estimated_rgbs:
        target_rgb = (
            rgb_dict.get('r', 128),
            rgb_dict.get('g', 128),
            rgb_dict.get('b', 128)
        )
        
        # For multi-RGB mode, don't filter by family to get diverse results
        family_filter = None if is_multi_rgb else color_family
        
        results_df = _find_k_nearest_colors(df, target_rgb, family_filter, k)
        
        for _, row in results_df.iterrows():
            color_name = to_native(row.get('color_name'))
            if color_name and color_name not in seen_colors:
                seen_colors.add(color_name)
                all_results.append({
                    "color_name": color_name,
                    "color_rgb": to_native(row.get('color_rgb'))
                })
    
    if not all_results:
        logger.info(f"No paint colors found for provided RGB estimates")
        return [{"info": f"No colors found matching the specified criteria."}]
    
    logger.info(f"Found {len(all_results)} unique colors from {len(estimated_rgbs)} RGB estimates")

    # Convert to RecommendedColor schema and save to state
    color_palette = []
    from com.homedepot.magic_apron_assistant.agents.paint_agent.tools.visualization import _to_rgb_string, _infer_color_characteristics
    
    for color in all_results:
        if "color_name" not in color: # Skip error/info messages
            continue
        rgb_val = color['color_rgb']
        
        # Convert rrr:ggg:bbb to rgb(r, g, b) format using existing helper
        rgb_formatted = _to_rgb_string(rgb_val) if rgb_val else ""
        
        # Find full details from the catalog
        full_color_details = DataUtils.get_color_by_name(color['color_name'])
        product_id = full_color_details.get('product_id')
        
        # Call SuperSKU API to get accurate brand line and sheen (e.g., "BEHR PREMIUM PLUS", "Satin")
        supersku_info = await _get_brand_sheen_from_supersku(product_id)
        
        # Use SuperSKU brand/sheen if available, otherwise fall back to catalog values
        brand_name = supersku_info.get('brand') or full_color_details.get('brand_name') or "BEHR"
        sheen_name = supersku_info.get('sheen') or full_color_details.get('sheen') or None
        
        # Get color characteristics from BigQuery brand/sheen properties tables
        hex_color = f"#{''.join([f'{int(c):02x}' for c in rgb_val.split(':')])}" if rgb_val else ""
        characteristics = await _infer_color_characteristics(
            color['color_name'], 
            hex_color, 
            brand_name=brand_name,
            sheen_name=sheen_name
        )
        
        # Get description from brand properties (now using accurate brand name from SuperSKU)
        description = DataUtils.get_brand_description(brand_name) or full_color_details.get('description') or ""
        
        color_palette.append({
            "omsId": product_id,
            "brand": brand_name,
            "name": color['color_name'],
            "paintCode": full_color_details.get('color_number', ''),
            "rgb": rgb_formatted,
            "colorCharacteristics": characteristics,
            "description": description
        })

    tool_context.state["recommended_colors"] = color_palette
    tool_context.state["new_color_recommendations_flag"] = True
    logger.info(f"Stored {len(color_palette)} colors in state")
    
    # Auto-select the first recommended color so users can visualize immediately
    if color_palette:
        first_color = color_palette[0]
        rgb_val = all_results[0]['color_rgb'] if all_results else ""
        hex_color = f"#{''.join([f'{int(c):02x}' for c in rgb_val.split(':')])}" if rgb_val else ""
        
        tool_context.state["selected_color"] = hex_color
        tool_context.state["selected_color_name"] = first_color.get("name")
        tool_context.state["selected_color_paint_code"] = first_color.get("paintCode")
        tool_context.state["selected_color_product_id"] = first_color.get("omsId")
        tool_context.state["selected_color_info"] = {
            "omsId": first_color.get("omsId"),
            "brand": first_color.get("brand", "BEHR"),
            "name": first_color.get("name"),
            "paintCode": first_color.get("paintCode"),
            "rgb": first_color.get("rgb"),
            "colorCharacteristics": first_color.get("colorCharacteristics", []),
            "description": first_color.get("description", ""),
        }
        logger.info(f"Auto-selected first recommended color: {first_color.get('name')} ({hex_color})")
        
        # If user already has an uploaded image, automatically trigger visualization
        # This provides a seamless experience - colors + visualization in one step
        user_images = tool_context.state.get("user_uploaded_images", [])
        if user_images and len(user_images) > 0:
            logger.info("User has uploaded image - marking visualization as required for automatic execution")
            tool_context.state["_requires_visualization"] = True
    
    # Return the full color palette with all details including colorCharacteristics
    # so that RouterToolsUtils can properly capture them in the function response
    return color_palette


class GetPaintColorCatalogTool(FunctionTool):
    """Custom FunctionTool for get_paint_color_catalog with explicit declaration."""
    def __init__(self):
        super().__init__(func=get_paint_color_catalog)

    def _get_declaration(self) -> Optional[FunctionDeclaration]:
        return get_paint_color_catalog_declaration()

get_paint_color_catalog_tool = GetPaintColorCatalogTool()
