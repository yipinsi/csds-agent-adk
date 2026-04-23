# paint_agent/tools/visualization.py

import logging
import asyncio
from typing import List, Dict, Optional, Any

from google.adk.tools import ToolContext, FunctionTool
from google.genai.types import FunctionDeclaration
from google.cloud import vision
from google.cloud.vision_v1.types import Likelihood

from com.homedepot.magic_apron_assistant.agents.paint_agent import (
    config,
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils import (
    DataUtils,
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils.RoomvoUtils import (
    RoomvoUtils,
    RoomvoErrorType,
    ROOMVO_ERROR_MESSAGES,
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils.ColorFormatUtils import to_native
from com.homedepot.magic_apron_assistant.agents.paint_agent.tools.declarations import (
    get_visualize_paint_color_declaration,
    get_set_selected_color_declaration,
)

logger = logging.getLogger(__name__)


# Cache the paint catalog DataFrame at module load
PAINT_CATALOG_DF = DataUtils.BigQueryData.paint_catalog_df


def _to_rgb_string(color_value: str) -> str:
    """Convert '#rrggbb' or 'r:g:b' to 'rgb(r, g, b)' for UI consumption."""
    try:
        if not color_value:
            return ""
        if color_value.startswith("#") and len(color_value) == 7:
            r = int(color_value[1:3], 16)
            g = int(color_value[3:5], 16)
            b = int(color_value[5:7], 16)
            return f"rgb({r}, {g}, {b})"
        parts = color_value.split(":")
        if len(parts) == 3:
            r, g, b = [int(p) for p in parts]
            return f"rgb({r}, {g}, {b})"
    except Exception:
        pass
    return ""


def _detect_safe_search_uri(uri):
    """
    Detects unsafe features in the file located in Google Cloud Storage or on the Web.
    Raises a ValueError if the image is flagged as inappropriate.
    """
    client = vision.ImageAnnotatorClient()
    image = vision.Image()
    image.source.image_uri = uri

    response = client.safe_search_detection(image=image)
    safe = response.safe_search_annotation

    likelihood_name = (
        "UNKNOWN", "VERY_UNLIKELY", "UNLIKELY", "POSSIBLE", "LIKELY", "VERY_LIKELY"
    )
    logger.info(f"Safe search results for {uri}:")
    logger.info(f"adult: {likelihood_name[safe.adult]}")
    logger.info(f"medical: {likelihood_name[safe.medical]}")
    logger.info(f"spoofed: {likelihood_name[safe.spoof]}")
    logger.info(f"violence: {likelihood_name[safe.violence]}")
    logger.info(f"racy: {likelihood_name[safe.racy]}")

    if safe.adult >= Likelihood.LIKELY or \
       safe.violence >= Likelihood.LIKELY or \
       safe.racy >= Likelihood.LIKELY:
        raise ValueError("Image was flagged as inappropriate and cannot be processed.")
    
    if response.error.message:
        raise Exception(
            "{}\nFor more info on error messages, check: "
            "https://cloud.google.com/apis/design/errors".format(response.error.message)
        )

async def _call_roomvo_api(
    tool_context: ToolContext, image_gcs_url: str, selected_color_hex: str
) -> tuple[str, str | None]:
    """Invoke the shared Roomvo paint helper.
    
    Returns:
        tuple: (visualization_url, error_type) where error_type is None on success
    """
    try:
        # Token is already fetched/cached inside call_paint_api via build_roomvo_headers
        # No need to pre-fetch here - removing redundant token call for performance
        result = await RoomvoUtils.call_paint_api(
            image_gcs_url=image_gcs_url,
            selected_color_hex=selected_color_hex,
            tool_context=tool_context,
        )
        
        # Check if result is a dict with error info (new format) or just URL (old format)
        if isinstance(result, dict):
            return result.get("url", image_gcs_url), result.get("error_type")
        
        # If we got back the original image, it means there was a fallback
        if result == image_gcs_url:
            # Check state for specific error info
            state = tool_context.state if tool_context else {}
            
            # CRITICAL: Check for explicit error type first (set by call_paint_api early returns)
            # This captures all pre-API-call failures (room creation, build, validation, etc.)
            last_error_type = state.get("roomvo_last_error_type")
            if last_error_type:
                logger.info(f"Detected error type from state: {last_error_type}")
                return result, last_error_type
            
            # Then check API status codes (only set if paint API was actually called)
            last_status = state.get("roomvo_last_paint_status")
            if last_status == 404:
                return result, RoomvoErrorType.ROOM_NOT_FOUND
            elif last_status == 403:
                return result, RoomvoErrorType.PERMISSION_DENIED
            elif last_status == 400:
                return result, RoomvoErrorType.BAD_REQUEST
            elif last_status and last_status >= 500:
                return result, RoomvoErrorType.CONNECTION_ERROR
            
            # If we get here, we have a fallback but no error info - this is the true unknown case
            logger.warning("Fallback occurred but no error tracking found in state. Check call_paint_api logs for details.")
            return result, RoomvoErrorType.UNKNOWN
        
        return result, RoomvoErrorType.NONE
    except asyncio.TimeoutError:
        logger.error("Roomvo paint call timed out")
        return image_gcs_url, RoomvoErrorType.TIMEOUT
    except Exception as exc:
        logger.error("Roomvo paint call failed: %s", exc)
        return image_gcs_url, RoomvoErrorType.UNKNOWN

def _find_similar_colors(base_color_name: str, base_color_rgb: str) -> List[Dict[str, str]]:
    """Finds similar colors from the paint catalog matching SelectedColor structure."""
    try:
        df = PAINT_CATALOG_DF
        if df.empty:
            return []
        
        base_match = df[df["color_name"].str.lower() == base_color_name.lower()]
        if base_match.empty:
            logger.warning(f"Base color '{base_color_name}' not found in catalog")
            return []
        
        base_family = to_native(base_match["color_family"].iloc[0]) if "color_family" in df.columns else None
        
        similar_colors: List[Dict[str, str]] = []
        if base_family:
            family_colors = df[
                (df["color_family"] == base_family) & 
                (df["color_name"].str.lower() != base_color_name.lower())
            ]
            
            for _, row in family_colors.head(4).iterrows():
                rgb_val = to_native(row['color_rgb'])
                hex_color = f"#{''.join([f'{int(c):02x}' for c in rgb_val.split(':')])}"
                color_number = to_native(row.get("color_number"))
                product_id = to_native(row.get("product_id"))
                sku_value = (
                    str(color_number)
                    if color_number is not None
                    else str(product_id) if product_id else ""
                )
                # Get brand, characteristics and description from BigQuery tables
                brand_name = to_native(row.get("brand_name")) or "BEHR"
                characteristics = DataUtils.get_color_characteristics(brand_name=brand_name)
                description = DataUtils.get_brand_description(brand_name)
                
                similar_colors.append({
                    "omsId": str(product_id) if product_id else None,
                    "brand": brand_name,
                    "name": to_native(row.get("color_name")) or "",
                    "paintCode": sku_value or "",
                    "rgb": hex_color,
                    "colorCharacteristics": characteristics,
                    "description": description,
                })
        
        logger.info(f"Found {len(similar_colors)} similar colors for {base_color_name}")
        return similar_colors
        
    except Exception as e:
        logger.error(f"Error finding similar colors: {e}")
        return []

def _generate_action_items(selected_color_name: str) -> List[str]:
    """Returns empty action items list (handled by frontend)."""
    return []

async def _infer_color_characteristics(color_name: str, hex_code: str, brand_name: str = None, sheen_name: str = None) -> List[str]:
    """
    Gets color characteristics from BigQuery brand/sheen properties tables.
    Falls back to basic color analysis if no brand/sheen info available.
    """
    try:
        # Try to get characteristics from BigQuery tables first
        characteristics = DataUtils.get_color_characteristics(brand_name=brand_name, sheen_name=sheen_name)
        
        if characteristics and characteristics != ["Neutral"]:
            return characteristics
        
        # Fallback: basic color analysis based on name
        color_name_lower = color_name.lower()
        characteristics = []
        
        # Warm colors
        if any(w in color_name_lower for w in ['red', 'orange', 'yellow', 'coral', 'peach', 'terracotta', 'warm', 'sunset']):
            characteristics.append("Warm")
        # Cool colors
        elif any(c in color_name_lower for c in ['blue', 'green', 'teal', 'aqua', 'cool', 'ice', 'frost', 'ocean', 'sea']):
            characteristics.append("Cool")
        # Neutral colors
        elif any(n in color_name_lower for n in ['gray', 'grey', 'beige', 'taupe', 'neutral', 'white', 'cream', 'ivory']):
            characteristics.append("Neutral")
        else:
            characteristics.append("Balanced")
        
        return characteristics if characteristics else ["Neutral"]
        
    except Exception as e:
        logger.warning(f"Could not infer characteristics for {color_name}: {e}")
        return ["Neutral"]

async def visualize_paint_color(tool_context: ToolContext, paint_colors: Optional[List[str]] = None) -> Dict:
    """
    Prepares data for color visualization, including generating the visualization image via Roomvo API.
    Sets all required state for the VisualizationComponent.
    
    If paint_colors is not provided, uses colors from the agent state.
    
    Priority logic:
    1. Frontend trigger (_requires_visualization=True): Use selected_color_name (already parsed from trigger message)
    2. selected_color_name exists (user clicked a color card): Use that color
    3. LLM provided paint_colors: Use those colors
    4. Fallback: Use recommended_colors from state
    """
    logger.info(f"Executing ASYNC tool 'visualize_paint_color' for invocation: {tool_context.invocation_id}")

    state = tool_context.state
    
    # Check if this is a frontend trigger (user clicked "Visualize X in my room" button)
    # _requires_visualization is set by setup_paint_state_callback when detecting the trigger pattern
    # In this case, selected_color_name was ALREADY parsed and set from the trigger message
    is_frontend_trigger = state.get("_requires_visualization", False)
    selected_name = state.get("selected_color_name")
    
    # Determine which color(s) to visualize based on priority
    if is_frontend_trigger and selected_name:
        # PRIORITY 1: Frontend trigger - color was parsed from message and set as selected_color_name
        # This happens when user clicks "Visualize Dark Everglade in my room" button
        paint_colors = [selected_name]
        logger.info(f"[Frontend trigger] Using selected_color_name from trigger: {paint_colors}")
        
        # IMPORTANT: Do NOT clear recommended_colors here!
        # The original recommendations from get_paint_color_catalog() should be preserved
        # They will be used as similar_colors for consistency in the UI
        # Clearing them causes regeneration via _find_similar_colors() which produces
        # different colors than the original vector search results
        if state.get("recommended_colors"):
            logger.info("Preserving existing recommended_colors from get_paint_color_catalog (not clearing)")
            
    elif selected_name and not paint_colors:
        # PRIORITY 2: User previously clicked a color card (frontend sent selectedColor)
        # and now asks to visualize without specifying a color
        paint_colors = [selected_name]
        logger.info(f"Using existing selected_color_name from state: {paint_colors}")
        
        # Keep recommended_colors if they exist (user may want to see the same palette)
        
    elif paint_colors:
        # PRIORITY 3: LLM provided specific colors (user asked "show me Ocean Blue")
        logger.info(f"Using LLM-provided paint_colors: {paint_colors}")
        
        # Clear recommended_colors to regenerate around the new color choice
        if state.get("recommended_colors"):
            logger.info("Clearing recommended_colors for new LLM color selection")
            tool_context.state["recommended_colors"] = None
            
    else:
        # PRIORITY 4: Fallback to recommended_colors or selected_color_info
        if state.get("recommended_colors") and len(state.get("recommended_colors")) > 0:
            recommended = state.get("recommended_colors")
            paint_colors = [c.get("name") for c in recommended if c.get("name")]
            logger.info(f"Fallback: using recommended_colors from state: {paint_colors}")
        elif state.get("selected_color_info") and state.get("selected_color_info", {}).get("name"):
            paint_colors = [state.get("selected_color_info", {}).get("name")]
            logger.info(f"Fallback: using selected_color_info name: {paint_colors}")
    
    if not paint_colors:
        return {
            "status": "info",
            "message": "I need to know which colors you'd like to visualize. Could you please select a color first?"
        }
    
    if 'user_uploaded_images' not in state or not state['user_uploaded_images']:
        logger.warning("Visualization tool called, but no user image is available in the state.")
        return {
            "status": "info", 
            "message": "To visualize that color, I need an image of your room first. Could you please upload one?"
        }
    
    uri_string = state['user_uploaded_images'][0]
    try:
        _detect_safe_search_uri(uri_string)
    except ValueError as e:
        logger.warning(f"Safe search violation for image {uri_string}: {e}")
        return {
            "status": "error",
            "message": "I'm sorry, I can't process this image because it was flagged as potentially inappropriate. Please upload a different picture of your room."
        }
    except Exception as e:
        logger.error(f"An unexpected error occurred during safe search: {e}")
        return {
            "status": "error",
            "message": "I'm sorry, I encountered an error while trying to analyze the image."
        }

    
    df = PAINT_CATALOG_DF
    if df.empty: 
        return {"error": "Paint catalog is unavailable."}

    names_lower = [name.lower() for name in paint_colors]
    df_filtered = df[df["color_name"].str.lower().isin(names_lower)]

    if df_filtered.empty: 
        return {"error": f"Could not find any of the requested colors: {paint_colors}"}

    # Process colors for recommendations
    async def process_color(color_row):
        rgb_val = to_native(color_row['color_rgb'])
        hex_color = f"#{''.join([f'{int(c):02x}' for c in rgb_val.split(':')])}"
        brand_name = to_native(color_row.get("brand_name")) or "BEHR"
        color_name = to_native(color_row["color_name"])
        characteristics = await _infer_color_characteristics(
            color_name, 
            hex_color, 
            brand_name=brand_name
        )
        return {
            "brand": brand_name,
            "name": color_name,
            "paintCode": to_native(color_row["color_number"]),
            "productId": to_native(color_row.get("product_id")),
            "rgb": hex_color,
            "colorCharacteristics": characteristics
        }

    tasks = [process_color(row) for _, row in df_filtered.head(4).iterrows()]
    processed_palette = await asyncio.gather(*tasks)

    # Build recommended_colors: selected color first, then similar colors from catalog
    # This ensures the user always sees the selected color + related options
    if not state.get("recommended_colors"):
        # Get the selected/primary color info
        primary_color_info = processed_palette[0] if processed_palette else None
        
        if primary_color_info:
            # Find similar colors from catalog to add to recommendations
            similar_from_catalog = _find_similar_colors(
                primary_color_info["name"], 
                primary_color_info["rgb"]
            )
            
            # Build new recommended_colors: primary color first, then up to 3 similar colors
            new_recommended = [primary_color_info]
            for similar in similar_from_catalog[:3]:
                # Convert similar color format to match processed_palette format
                new_recommended.append({
                    "brand": similar.get("brand", "BEHR"),
                    "name": similar.get("name"),
                    "paintCode": similar.get("paintCode"),
                    "productId": similar.get("omsId"),
                    "rgb": similar.get("rgb"),
                    "colorCharacteristics": similar.get("colorCharacteristics", []),
                })
            
            tool_context.state["recommended_colors"] = new_recommended
            tool_context.state["new_color_recommendations_flag"] = True
            logger.info(f"Built recommended_colors with selected + {len(new_recommended)-1} similar: {[c.get('name') for c in new_recommended]}")
        else:
            tool_context.state["recommended_colors"] = processed_palette
            tool_context.state["new_color_recommendations_flag"] = True
            logger.info("Recommended colors captured in state: %s", processed_palette)
    else:
        logger.info("Preserving existing recommended_colors from state (not overwriting)")
    
    # Set both the regular flag AND the turn-specific marker
    # _visualization_called_this_turn is ONLY set by this tool, never loaded from BigTable
    # This ensures build_paint_context_callback knows visualization was called THIS turn
    tool_context.state["visualization_flag"] = True
    tool_context.state["_visualization_called_this_turn"] = True
    logger.info("[visualize_paint_color] Set visualization_flag=True and _visualization_called_this_turn=True")

    # IMPORTANT: Use existing selected_color from state if available
    # This preserves the user's original selection from get_paint_color_catalog
    existing_selected_color = state.get("selected_color")
    existing_selected_name = state.get("selected_color_name")
    existing_selected_info = state.get("selected_color_info")
    
    # If we have omsId but missing rgb/color info, retrieve from catalog
    if existing_selected_info and existing_selected_info.get("omsId"):
        oms_id = str(existing_selected_info.get("omsId"))
        missing_rgb = not existing_selected_info.get("rgb") or not existing_selected_color
        missing_name = not existing_selected_info.get("name") or not existing_selected_name
        
        if missing_rgb or missing_name:
            logger.info(f"Selected color has omsId ({oms_id}) but missing rgb/name, looking up in catalog...")
            # Try to find by product_id/omsId in catalog
            catalog_match = df[df["product_id"].astype(str) == oms_id]
            if not catalog_match.empty:
                row = catalog_match.iloc[0]
                rgb_val = to_native(row['color_rgb'])
                hex_color = f"#{''.join([f'{int(c):02x}' for c in rgb_val.split(':')])}"
                color_name = to_native(row.get("color_name")) or ""
                
                if missing_rgb:
                    existing_selected_color = hex_color
                    existing_selected_info["rgb"] = _to_rgb_string(hex_color) or hex_color
                    logger.info(f"Retrieved rgb from catalog: {hex_color}")
                if missing_name:
                    existing_selected_name = color_name
                    existing_selected_info["name"] = color_name
                    logger.info(f"Retrieved color name from catalog: {color_name}")
                
                # Also fill in other missing fields if available
                if not existing_selected_info.get("paintCode"):
                    existing_selected_info["paintCode"] = to_native(row.get("color_number"))
                if not existing_selected_info.get("brand"):
                    existing_selected_info["brand"] = to_native(row.get("brand_name")) or "BEHR"
                
                # Update state with retrieved info
                tool_context.state["selected_color"] = existing_selected_color
                tool_context.state["selected_color_name"] = existing_selected_name
                tool_context.state["selected_color_info"] = existing_selected_info
    
    if existing_selected_color and existing_selected_name:
        # Use the existing selection - don't overwrite!
        selected_color_hex = existing_selected_color
        selected_color_name = existing_selected_name
        logger.info(f"Using existing selected color from state: {selected_color_name} ({selected_color_hex})")
        
        # Find this color in processed_palette to get full info if needed
        primary_color = next(
            (c for c in processed_palette if c.get("name", "").lower() == selected_color_name.lower()),
            processed_palette[0] if processed_palette else None
        )
    else:
        # No existing selection - use first from palette
        primary_color = processed_palette[0] if processed_palette else None
        if primary_color:
            selected_color_hex = primary_color["rgb"]
            selected_color_name = primary_color["name"]
            logger.info(f"No existing selection, using first color: {selected_color_name}")
    
    # Always set selected_color_info when visualization happens
    # This ensures the color is available for purchasing after visualization
    if primary_color:
        tool_context.state["selected_color"] = selected_color_hex
        tool_context.state["selected_color_name"] = selected_color_name
        tool_context.state["selected_color_paint_code"] = primary_color.get("paintCode")
        tool_context.state["selected_color_product_id"] = primary_color.get("productId")
        brand_name = primary_color.get("brand", "BEHR")
        tool_context.state["selected_color_info"] = {
            "omsId": primary_color.get("productId"),
            "brand": brand_name,
            "name": selected_color_name,
            "paintCode": primary_color.get("paintCode"),
            "rgb": _to_rgb_string(selected_color_hex) or selected_color_hex,
            "colorCharacteristics": primary_color.get("colorCharacteristics") or [],
            "description": DataUtils.get_brand_description(brand_name),
        }
        logger.info(f"Set selected_color_info for visualization: {selected_color_name} (omsId: {primary_color.get('productId')})")
    
    # Continue with visualization even if selected_color_info already existed
    # STACK APPROACH: similar_colors = ALL recommended_colors (including the selected one)
    # The selected color is at index 0 (first in the stack)
    existing_recommended = tool_context.state.get("recommended_colors", [])
    if existing_recommended:
        # Include ALL recommended colors (including selected at index 0)
        similar_colors = [
            {
                "omsId": c.get("omsId") or c.get("productId"),
                "brand": c.get("brand", "BEHR"),
                "name": c.get("name"),
                "paintCode": c.get("paintCode"),
                "rgb": c.get("rgb"),
                "colorCharacteristics": c.get("colorCharacteristics", []),
                "description": c.get("description", ""),
            }
            for c in existing_recommended
        ][:5]  # Take up to 5 colors (selected + 4 similar)
        logger.info(f"Using {len(similar_colors)} recommended colors as similar colors (includes selected)")
    else:
        # Fallback to finding similar colors from catalog if no recommendations exist
        similar_colors = _find_similar_colors(selected_color_name, selected_color_hex)
    tool_context.state["similar_colors"] = similar_colors
    
    action_items = _generate_action_items(selected_color_name)
    tool_context.state["action_items"] = action_items
    
    if "saved_colors" not in tool_context.state:
        tool_context.state["saved_colors"] = []
    
    user_image_url = state['user_uploaded_images'][0]
    
    try:
        visualization_url, error_type = await _call_roomvo_api(tool_context, user_image_url, selected_color_hex)
        tool_context.state["last_visualized_image"] = visualization_url
        
        # Handle specific Roomvo errors with user-friendly messages
        if error_type:
            error_message = ROOMVO_ERROR_MESSAGES.get(error_type, ROOMVO_ERROR_MESSAGES[RoomvoErrorType.UNKNOWN])
            logger.warning(f"Roomvo error for {selected_color_name}: {error_type}")
            
            # Store error info in state for potential retry logic
            tool_context.state["roomvo_last_error_type"] = error_type
            tool_context.state["roomvo_last_error_message"] = error_message
            
            # CRITICAL: Reset visualization flags on error - don't show broken visualization UI
            tool_context.state["visualization_flag"] = False
            tool_context.state["_visualization_called_this_turn"] = False
            logger.info("[visualize_paint_color] Reset visualization flags due to error: %s", error_type)
            
            return {
                "status": "partial_success",
                "error_type": error_type,
                "message": error_message
            }
        
        logger.info(f"Successfully generated visualization for {selected_color_name}")
        # Clear any previous error state on success
        # Note: Use safe deletion pattern since ADK State objects may not support .pop()
        if "roomvo_last_error_type" in tool_context.state:
            tool_context.state["roomvo_last_error_type"] = None
        if "roomvo_last_error_message" in tool_context.state:
            tool_context.state["roomvo_last_error_message"] = None
        
        return {
            "status": "success", 
            "message": f"Visualization ready for {selected_color_name} and {len(processed_palette)-1} other colors. The room has been visualized with your selected color!"
        }
    except Exception as e:
        logger.error(f"Error generating visualization: {e}")
        # IMPORTANT: Do NOT overwrite last_visualized_image with original image on error
        # Keep any existing visualization URL or Roomvo URI so frontend can still show results
        # Only set to original if there's absolutely no visualization available
        existing_viz = tool_context.state.get("roomvo_last_visualization_uri") or tool_context.state.get("last_visualized_image")
        if not existing_viz:
            tool_context.state["last_visualized_image"] = user_image_url
        
        # Store error state for debugging
        tool_context.state["roomvo_last_error_type"] = RoomvoErrorType.UNKNOWN
        tool_context.state["roomvo_last_error_message"] = ROOMVO_ERROR_MESSAGES[RoomvoErrorType.UNKNOWN]
        
        # CRITICAL: Reset visualization flags on error - don't show broken visualization UI
        tool_context.state["visualization_flag"] = False
        tool_context.state["_visualization_called_this_turn"] = False
        logger.info("[visualize_paint_color] Reset visualization flags due to exception: %s", e)
        
        return {
            "status": "partial_success",
            "error_type": RoomvoErrorType.UNKNOWN,
            "message": ROOMVO_ERROR_MESSAGES[RoomvoErrorType.UNKNOWN]
        }


class VisualizePaintColorTool(FunctionTool):
    def __init__(self):
        super().__init__(func=visualize_paint_color)

    def _get_declaration(self) -> Optional[FunctionDeclaration]:
        return get_visualize_paint_color_declaration()

visualize_paint_color_tool = VisualizePaintColorTool()


def _clean_color_name(raw_color_name: str) -> str:
    """
    Cleans a color name by removing codes, SKUs, and RGB values.
    
    Examples:
        "Secret Meadow - S360-6 - rgb(114, 117, 79)" -> "Secret Meadow"
        "Ocean Abyss - MQ6-01" -> "Ocean Abyss"
        "Polar Bear" -> "Polar Bear"
    """
    import re
    
    # Remove RGB patterns like "rgb(114, 117, 79)" or "rgb(114,117,79)"
    cleaned = re.sub(r'\s*-?\s*rgb\s*\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*\)', '', raw_color_name, flags=re.IGNORECASE)
    
    # Remove color codes like "- S360-6", "- MQ6-01", "- PPU12-14"
    # Pattern: dash followed by alphanumeric code
    cleaned = re.sub(r'\s*-\s*[A-Z]{1,3}\d+[-\d]*', '', cleaned, flags=re.IGNORECASE)
    
    # Remove any trailing dashes or whitespace
    cleaned = cleaned.strip(' -')
    
    return cleaned

def set_selected_color(tool_context: ToolContext, color_name: str) -> str:
    """
    Sets a specific color as the selected color for visualization.
    Updates similar colors and action items based on the selection.
    Handles color names with codes/SKUs by extracting just the color name.
    """
    # Clean the color name to remove codes and RGB values
    clean_name = _clean_color_name(color_name)
    logger.info(f"Setting selected color: '{color_name}' -> cleaned to: '{clean_name}'")

    df = PAINT_CATALOG_DF
    if df.empty:
        return "Paint catalog is currently unavailable."
    
    # Try exact match first with cleaned name
    color_match = df[df["color_name"].str.lower() == clean_name.lower()]
    
    # If no match with cleaned name, try with original name
    if color_match.empty:
        color_match = df[df["color_name"].str.lower() == color_name.lower()]
    
    # If still no match, try partial match (color name might be incomplete)
    if color_match.empty:
        color_match = df[df["color_name"].str.lower().str.contains(clean_name.lower(), na=False)]
        if not color_match.empty:
            logger.info(f"Used partial match for '{clean_name}', found: {color_match['color_name'].iloc[0]}")
    
    if color_match.empty:
        return f"Could not find the color '{clean_name}' in our catalog. Please check the color name or try browsing our color catalog."
    
    color_row = color_match.iloc[0]
    actual_color_name = to_native(color_row["color_name"])
    rgb_val = color_row['color_rgb']
    hex_color = f"#{''.join([f'{int(c):02x}' for c in rgb_val.split(':')])}"
    
    tool_context.state["selected_color"] = hex_color
    tool_context.state["selected_color_name"] = actual_color_name
    tool_context.state["selected_color_paint_code"] = to_native(color_row.get("color_number"))
    tool_context.state["selected_color_product_id"] = to_native(color_row.get("product_id"))
    brand_name = to_native(color_row.get("brand_name")) or "BEHR"
    characteristics = DataUtils.get_color_characteristics(brand_name=brand_name)
    selected_color_info = {
        "omsId": to_native(color_row.get("product_id")),
        "brand": brand_name,
        "name": actual_color_name,
        "paintCode": to_native(color_row.get("color_number")),
        "rgb": _to_rgb_string(color_row.get("color_rgb")) or hex_color,
        "colorCharacteristics": characteristics,
        "description": DataUtils.get_brand_description(brand_name),
    }
    tool_context.state["selected_color_info"] = selected_color_info
    
    # STACK APPROACH: Push selected color to the front of recommended_colors
    # This unifies the visualization logic - recommended_colors[0] is always the color to visualize
    existing_recommended = tool_context.state.get("recommended_colors") or []
    
    # Remove if already exists (avoid duplicates) then insert at front
    existing_recommended = [
        c for c in existing_recommended 
        if c.get("name", "").lower() != actual_color_name.lower()
    ]
    existing_recommended.insert(0, selected_color_info)
    
    # Keep max 5 colors in the stack
    tool_context.state["recommended_colors"] = existing_recommended[:5]
    tool_context.state["new_color_recommendations_flag"] = True
    logger.info(f"Pushed {actual_color_name} to front of recommended_colors (total: {len(existing_recommended[:5])})")
    
    # similar_colors now includes ALL recommended_colors (including selected)
    tool_context.state["similar_colors"] = tool_context.state["recommended_colors"]
    
    action_items = _generate_action_items(actual_color_name)
    tool_context.state["action_items"] = action_items
    
    if "saved_colors" not in tool_context.state:
        tool_context.state["saved_colors"] = []
    
    logger.info(f"Selected color set to {actual_color_name} ({hex_color})")
    return f"Perfect! I've set {actual_color_name} as your selected color."


class SetSelectedColorTool(FunctionTool):
    """Custom FunctionTool for set_selected_color with explicit declaration."""
    def __init__(self):
        super().__init__(func=set_selected_color)

    def _get_declaration(self) -> Optional[FunctionDeclaration]:
        return get_set_selected_color_declaration()

set_selected_color_tool = SetSelectedColorTool()
