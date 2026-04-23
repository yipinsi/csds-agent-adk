# paint_agent/agent.py

import json
import logging
import re
from typing import Optional, Any, Dict

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.events import Event, EventActions
from google.genai import types
from google.adk.planners import BuiltInPlanner

from . import config, tools
from com.homedepot.magic_apron_assistant.agents.paint_agent.PaintAgentPrompts import FULL_SYSTEM_PROMPT
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils.DataUtils import (
    BigQueryData,
    get_color_by_name,
    get_brand_description,
)
from com.homedepot.magic_apron_assistant.utils.database_utils.CloudStorageUtils import CloudStorageUtils
from com.homedepot.magic_apron_assistant.agents.common.utils.BigTableSessionServices import BigTableSessionService

logger = logging.getLogger(__name__)


def _enrich_color_from_catalog(color_info: Dict) -> Dict:
    """
    Enriches incomplete color info from the paint catalog.
    
    When the frontend sends selectedColor with partial info (e.g., brand="BEHR" instead 
    of "BEHR PREMIUM PLUS"), this function looks up the full details from the catalog.
    
    Lookup priority:
    1. Paint code (color_number) - most reliable identifier
    2. Color name - fallback if paint code not available
    3. OMS ID - last resort
    
    Args:
        color_info: Dict with partial color info (name, rgb, paintCode, brand, omsId, etc.)
    
    Returns:
        Enriched color info dict with complete brand, description, and other fields.
    """
    color_name = color_info.get("name", "")
    paint_code = color_info.get("paintCode", "")
    oms_id = color_info.get("omsId")
    
    # Need at least one identifier to do lookup
    if not color_name and not paint_code and not oms_id:
        return color_info
    
    catalog_color = None
    df = BigQueryData.paint_catalog_df
    
    # Priority 1: Look up by paint code (most reliable identifier)
    if paint_code and not df.empty:
        match = df[df["color_number"] == paint_code]
        if not match.empty:
            catalog_color = {k: v for k, v in match.iloc[0].to_dict().items()}
            logger.info(f"[EnrichColor] Found color by paint code: {paint_code}")
    
    # Priority 2: Look up by color name
    if not catalog_color and color_name:
        catalog_color = get_color_by_name(color_name)
        if catalog_color:
            logger.info(f"[EnrichColor] Found color by name: {color_name}")
    
    # Priority 3: Look up by OMS ID
    if not catalog_color and oms_id and not df.empty:
        match = df[df["oms_id"] == oms_id]
        if not match.empty:
            catalog_color = {k: v for k, v in match.iloc[0].to_dict().items()}
            logger.info(f"[EnrichColor] Found color by omsId: {oms_id}")
    
    if not catalog_color:
        identifier = paint_code or color_name or str(oms_id)
        logger.info(f"[EnrichColor] Color '{identifier}' not found in catalog, keeping original info")
        return color_info
    
    # Determine the full brand name from catalog
    catalog_brand = catalog_color.get("brand_name", "")
    current_brand = color_info.get("brand", "")
    
    # If current brand is incomplete (e.g., "BEHR" instead of "BEHR PREMIUM PLUS"), use catalog brand
    # Common pattern: frontend sends "BEHR" but catalog has "BEHR PREMIUM PLUS"
    if catalog_brand and (not current_brand or len(catalog_brand) > len(current_brand)):
        enriched_brand = catalog_brand
        logger.info(f"[EnrichColor] Enriched brand: '{current_brand}' -> '{enriched_brand}'")
    else:
        enriched_brand = current_brand or catalog_brand or "BEHR"
    
    # Get the full brand description
    enriched_description = get_brand_description(enriched_brand)
    
    # Build enriched color info, preferring catalog values for missing/empty fields
    enriched_info = {
        "name": color_info.get("name") or catalog_color.get("color_name", ""),
        "rgb": color_info.get("rgb") or catalog_color.get("rgb", ""),
        "paintCode": color_info.get("paintCode") or catalog_color.get("color_number", ""),
        "brand": enriched_brand,
        "omsId": color_info.get("omsId") or catalog_color.get("oms_id"),
        "colorCharacteristics": color_info.get("colorCharacteristics") or [],
        "description": enriched_description or color_info.get("description", ""),
    }
    
    logger.info(f"[EnrichColor] Enriched color info for '{color_name}': brand='{enriched_brand}'")
    return enriched_info


async def setup_paint_state_callback(
    callback_context: CallbackContext
) -> None:
    """
    Before agent callback that sets up paint-specific state.
    
    This replaces the custom PaintAgentTool logic and runs BEFORE the paint agent starts.
    It extracts context from the original request (stored by RouterAgentService) and
    sets up paint-specific state like storeId, deliveryZip, user images, and chat history.
    
    Note: before_agent_callback receives only CallbackContext (no content parameter).
    """
    try:
        # Access user_id and session_id from CallbackContext
        user_id = callback_context.session.user_id
        session_id = callback_context.session.id
        state = callback_context.state
        
        # Get original request body from state (stored by RouterAgentService as JSON string)
        request_json = state.get("request_json") or "{}"
        try:
            request_body = json.loads(request_json) if isinstance(request_json, str) else request_json
        except json.JSONDecodeError as e:
            logger.error(f"[SetupPaintState] Failed to parse request_json: {e}")
            request_body = {}
        
        logger.info(
            "[SetupPaintState] callback triggered user_id=%s session_id=%s request_keys=%s",
            user_id,
            session_id,
            list(request_body.keys())
        )
        
        # Note: Chat history is managed by ADK through session.events
        # No need to manually load from BigTable - the Runner handles this
        
        # Extract user context
        user_context = request_body.get("userContext", {})
        store_id = user_context.get("storeId", "121")
        delivery_zip = user_context.get("zipCode", "30339")
        
        # Log current visualization_flag value BEFORE we reset it
        current_viz_flag = state.get("visualization_flag")
        logger.info(
            "[SetupPaintState] Current visualization_flag in state BEFORE reset: %s",
            current_viz_flag
        )
        
        # Setup paint-specific state
        paint_state = {
            "user_id": user_id,
            "session_id": session_id,
            "storeId": store_id,
            "deliveryZip": delivery_zip,
            "visualization_flag": False,  # ALWAYS reset to False at start of each turn
        }
        
        # Extract paint context from request
        paint_context = request_body.get("paintContext") or {}
        
        # Handle user uploaded image from paintContext
        paint_image = paint_context.get("image")
        
        if paint_image:
            logger.info(f"[SetupPaintState] Found image in request: {paint_image[:80]}...")
            
            # Check if this is a NEW image (different from what we already have)
            existing_images = state.get("user_uploaded_images") or []
            existing_image = existing_images[0] if existing_images else None
            is_new_image = (existing_image != paint_image)
            
            paint_state["user_uploaded_images"] = [paint_image]
            
            # IMPORTANT: Only clear Roomvo room cache when a DIFFERENT image is uploaded
            # This allows reusing the same room when user just changes colors
            if is_new_image:
                paint_state["roomvo_room_id"] = None
                paint_state["roomvo_visitor_id"] = None
                paint_state["roomvo_product_instances"] = None
                logger.info("[SetupPaintState] NEW image detected - cleared Roomvo cache for new room creation")
            else:
                logger.info("[SetupPaintState] Same image as before - keeping existing Roomvo room for color change")
        
        # CRITICAL: Handle selectedColor from paintContext
        # If the request includes a selectedColor, load it into state so agent knows it's already selected
        selected_color = paint_context.get("selectedColor")
        if selected_color:
            # Extract color information from the request
            color_name = selected_color.get("name")
            color_rgb = selected_color.get("rgb")
            color_code = selected_color.get("paintCode")
            color_brand = selected_color.get("brand")
            color_oms_id = selected_color.get("omsId")
            
            if color_name:
                logger.info(f"[SetupPaintState] Found selectedColor in request: {color_name} ({color_rgb})")
                
                # Build initial color info from request
                initial_color_info = {
                    "name": color_name,
                    "rgb": color_rgb,
                    "paintCode": color_code,
                    "brand": color_brand or "BEHR",
                    "omsId": color_oms_id,
                    "colorCharacteristics": selected_color.get("colorCharacteristics", []),
                    "description": selected_color.get("description", "")
                }
                
                # ENRICH: When color info is incomplete (e.g., brand="BEHR" instead of 
                # "BEHR PREMIUM PLUS", or missing description), enrich from paint catalog
                enriched_color_info = _enrich_color_from_catalog(initial_color_info)
                
                # Set up selected color state with enriched info
                paint_state["selected_color_name"] = enriched_color_info.get("name", color_name)
                paint_state["selected_color"] = enriched_color_info.get("rgb", color_rgb)
                paint_state["selected_color_paint_code"] = enriched_color_info.get("paintCode", color_code)
                paint_state["selected_color_product_id"] = enriched_color_info.get("omsId", color_oms_id)
                paint_state["selected_color_info"] = enriched_color_info
                
                # STACK APPROACH: Push selected color to front of recommended_colors
                existing_recommended = state.get("recommended_colors") or []
                # Remove if already exists (avoid duplicates) then insert at front
                existing_recommended = [
                    c for c in existing_recommended 
                    if c.get("name", "").lower() != enriched_color_info.get("name", "").lower()
                ]
                existing_recommended.insert(0, enriched_color_info)
                paint_state["recommended_colors"] = existing_recommended[:5]  # Keep max 5
                paint_state["new_color_recommendations_flag"] = True
                
                logger.info(
                    f"[SetupPaintState] Loaded selectedColor into state: {enriched_color_info.get('name')} "
                    f"(brand: {enriched_color_info.get('brand')}, omsId: {enriched_color_info.get('omsId')}) "
                    f"- pushed to front of recommended_colors (total: {len(existing_recommended[:5])})"
                )
        
        # CRITICAL: Detect visualization request patterns (SIMILAR COLOR CLICK from UI)
        # Pattern: "Show me all of the room walls painted with this color: ColorName - Code - rgb(R, G, B)"
        # The color in this message may be DIFFERENT from selectedColor (user clicked a similar color)
        # We must parse the color from the prompt and set it as the NEW selected color
        user_question = request_body.get("questionContext", {}).get("userQuestion", "")
        
        if user_question and "Show me all of the room walls painted with this color:" in user_question:
            logger.info("[SetupPaintState] Detected SIMILAR COLOR CLICK pattern - visualization REQUIRED")
            paint_state["_requires_visualization"] = True
            
            # Parse color info from the message: "ColorName - PaintCode - rgb(R, G, B)"
            # Note: Use .+? (lazy) to handle paint codes with hyphens like M460-1, N440-7, etc.
            pattern = r"Show me all of the room walls painted with this color:\s*(.+?)\s+-\s+(.+?)\s+-\s+rgb\((\d+),\s*(\d+),\s*(\d+)\)"
            match = re.search(pattern, user_question)
            
            if match:
                parsed_color_name = match.group(1).strip()
                parsed_paint_code = match.group(2).strip()
                parsed_r, parsed_g, parsed_b = match.group(3), match.group(4), match.group(5)
                parsed_rgb = f"rgb({parsed_r}, {parsed_g}, {parsed_b})"
                
                logger.info(f"[SetupPaintState] Parsed color from trigger: name='{parsed_color_name}', code='{parsed_paint_code}', rgb='{parsed_rgb}'")
                
                # Look up full color details from catalog using the parsed name
                catalog_color = get_color_by_name(parsed_color_name)
                
                if catalog_color:
                    # Build enriched color info from catalog
                    enriched_trigger_color = {
                        "name": catalog_color.get("color_name", parsed_color_name),
                        "rgb": parsed_rgb,
                        "paintCode": catalog_color.get("color_number", parsed_paint_code),
                        "brand": catalog_color.get("brand_name", "BEHR"),
                        "omsId": catalog_color.get("oms_id") or catalog_color.get("product_id"),
                        "colorCharacteristics": [],
                        "description": get_brand_description(catalog_color.get("brand_name", "BEHR")),
                    }
                    logger.info(f"[SetupPaintState] Found color in catalog: omsId={enriched_trigger_color.get('omsId')}, brand={enriched_trigger_color.get('brand')}")
                else:
                    # Color not in catalog, use parsed values
                    enriched_trigger_color = {
                        "name": parsed_color_name,
                        "rgb": parsed_rgb,
                        "paintCode": parsed_paint_code,
                        "brand": "BEHR",
                        "omsId": None,
                        "colorCharacteristics": [],
                        "description": "",
                    }
                    logger.warning(f"[SetupPaintState] Color '{parsed_color_name}' not found in catalog, using parsed values")
                
                # SET the parsed color as the NEW selected color (overrides any previous selection)
                paint_state["selected_color_name"] = enriched_trigger_color.get("name")
                paint_state["selected_color"] = enriched_trigger_color.get("rgb")
                paint_state["selected_color_paint_code"] = enriched_trigger_color.get("paintCode")
                paint_state["selected_color_product_id"] = enriched_trigger_color.get("omsId")
                paint_state["selected_color_info"] = enriched_trigger_color
                
                logger.info(f"[SetupPaintState] Set NEW selected color from trigger: {enriched_trigger_color.get('name')} (omsId: {enriched_trigger_color.get('omsId')})")
            else:
                logger.warning(f"[SetupPaintState] Could not parse color info from trigger message: {user_question[:100]}")
        
        # Update state - ADK automatically persists this
        state.update(paint_state)
        
        # Verify visualization_flag was actually set to False
        final_viz_flag = state.get("visualization_flag")
        logger.info(
            "[SetupPaintState] State configured store=%s zip=%s has_image=%s visualization_flag=%s (should be False)",
            store_id,
            delivery_zip,
            bool(paint_image),
            final_viz_flag
        )
        
    except Exception as e:
        logger.error(f"[SetupPaintState] Error: {e}", exc_info=True)


async def build_paint_context_callback(
    callback_context,
    agent_response=None
) -> None:
    """
    After agent callback that builds paintContext from session state.
    Runs AFTER the paint agent finishes execution.
    
    This callback:
    1. Builds the paintContext dict from the session state
    2. Stores it in state as "_paint_context_output" for RouterAgentService to retrieve
    3. Marks flags for reset (handled by RouterAgentService)
    
    Args:
        callback_context: ADK CallbackContext with session and state
        agent_response: The agent's response (optional, not used here)
    """
    try:
        state = callback_context.state
        
        logger.info("[BuildPaintContext] After agent callback triggered, building paint context from state")
        
        from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils.ColorFormatUtils import normalize_selected_color
        from com.homedepot.magic_apron_assistant.agents.paint_agent.schemas import (
            RouterPaintContext, VisualizationComponent, SelectedColor, ImageSize
        )
        
        # CRITICAL: Use _visualization_called_this_turn to determine if viz should show
        # This flag is ONLY set by visualize_paint_color tool and never loaded from BigTable
        # This avoids the state persistence issue where visualization_flag carries over from previous turns
        visualization_called_this_turn = state.get("_visualization_called_this_turn", False)
        
        # Also check the regular flag as fallback
        visualization_flag_from_state = state.get("visualization_flag", False)
        
        # Check if visualization was required (similar color click pattern)
        requires_visualization = state.get("_requires_visualization", False)
        
        logger.info(
            "[BuildPaintContext] Initial state check: _visualization_called_this_turn=%s, "
            "visualization_flag_from_state=%s, _requires_visualization=%s",
            visualization_called_this_turn,
            visualization_flag_from_state,
            requires_visualization
        )
        
        # CRITICAL FIX: Check if visualization was required but not performed
        # This handles the bug where the LLM outputs "tool_code print(...)" instead of calling the tool
        if requires_visualization and not visualization_called_this_turn:
            logger.warning(
                "[BuildPaintContext] BUG DETECTED: Visualization was REQUIRED but not called! "
                "Triggering forced visualization now..."
            )
            # Call the actual visualize_paint_color tool directly
            from com.homedepot.magic_apron_assistant.agents.paint_agent.tools.visualization import (
                visualize_paint_color
            )
            try:
                # Check for previous Roomvo errors before forcing visualization
                previous_roomvo_error = state.get("roomvo_last_error_type")
                if previous_roomvo_error:
                    logger.info(
                        "[BuildPaintContext] Skipping forced visualization due to previous Roomvo error: %s",
                        previous_roomvo_error
                    )
                else:
                    # CallbackContext has .state just like ToolContext, so we can use it directly
                    await visualize_paint_color(callback_context)
                    visualization_called_this_turn = state.get("_visualization_called_this_turn", False)
                    logger.info(
                        "[BuildPaintContext] Forced visualization complete, flag=%s",
                        visualization_called_this_turn
                    )
            except Exception as viz_error:
                logger.error(
                    "[BuildPaintContext] Forced visualization failed: %s",
                    viz_error,
                    exc_info=True
                )
        
        # Use the turn-specific flag as the primary indicator
        visualization_flag = visualization_called_this_turn
        
        # Get selected color
        selected_color_raw = state.get("selected_color_info") or state.get("selected_color")
        selected_color_dict = normalize_selected_color(selected_color_raw)
        selected_color = SelectedColor(**selected_color_dict) if selected_color_dict else None
        
        # Get image size
        image_size_raw = state.get("visualization_image_size")
        image_size = ImageSize(**image_size_raw) if isinstance(image_size_raw, dict) else None
        
        # Convert GCS URI to base64 for colored image
        colored_image_uri = state.get("roomvo_last_visualization_uri") or state.get("last_visualized_image")
        colored_image_base64 = None
        if colored_image_uri:
            logger.info(f"[BuildPaintContext] Converting colored image GCS URI to base64: {colored_image_uri}")
            colored_image_base64 = await CloudStorageUtils.convert_gcs_uri_to_base64(colored_image_uri)
        
        # Build visualization component
        visualization_component = VisualizationComponent(
            coloredImage=colored_image_base64,
            imageSize=image_size,
            similarColors=state.get("similar_colors") or [],
            savedColors=state.get("saved_colors") or [],
            actionItems=state.get("action_items") or [],
        )
        
        # Handle recommended_colors - only show if new (first time)
        # Data persists in state for agent memory, but output is cleared after first show
        new_recommendations_flag = state.get("new_color_recommendations_flag", False)
        recommended_colors = state.get("recommended_colors") or [] if new_recommendations_flag else []
        
        # Handle productLists - only show if new (first time)
        new_products_flag = state.get("new_product_lists_flag", False)
        product_lists = state.get("product_lists") or [] if new_products_flag else []
        
        # NOTE: visualization_flag was already read at the start of this callback
        # and is only True if:
        # 1. visualize_paint_color tool was explicitly called THIS turn, OR
        # 2. We forced visualization above due to _requires_visualization

        # When showing visualization, hide recommended colors to avoid UI clutter
        if visualization_flag:
            recommended_colors = []

        paint_context = RouterPaintContext(
            recommended_colors=recommended_colors,
            visualization_flag=visualization_flag,
            selectedColor=selected_color,
            visualizationComponent=visualization_component,
            productLists=product_lists,
        )
        
        # Store the paint context output in state for RouterAgentService to retrieve
        # Use by_alias=True to ensure JSON output uses camelCase for frontend compatibility
        state["_paint_context_output"] = paint_context.model_dump(by_alias=True)
        
        # Mark flags that need to be reset (RouterAgentService will handle the actual reset)
        # visualization_flag is always reset after showing - it's a one-time display signal
        # _visualization_called_this_turn is always cleared (it's a turn-only flag)
        state["_flags_to_reset"] = {
            "new_color_recommendations": new_recommendations_flag,
            "new_product_lists": new_products_flag,
            "visualization": visualization_flag,  # Reset visualization flag after showing
            "visualization_called_this_turn": True,  # Always clear the turn-specific marker
        }
        
        logger.info(
            "[BuildPaintContext] Paint context built - has_color=%s has_viz=%s rec_colors=%d products=%d flags_reset=%s",
            selected_color is not None,
            colored_image_base64 is not None,
            len(recommended_colors),
            len(product_lists),
            state["_flags_to_reset"]
        )
        
        # CRITICAL: Persist state changes to BigTable so RouterAgentService can retrieve them
        # when it refreshes the session. callback_context.state updates are in-memory only.
        try:
            session = callback_context.session
            session_service = BigTableSessionService()
            
            # Build state_delta with the paint context output and relevant state
            # Note: callback_context.state IS session.state, no need to sync
            state_delta = {
                "_paint_context_output": state["_paint_context_output"],
                "_flags_to_reset": state["_flags_to_reset"],
                "visualization_flag": visualization_flag,
                # Don't persist _visualization_called_this_turn - it's turn-only
            }
            
            # Include other relevant paint state that may have changed during tool execution
            for key in ["selected_color_info", "selected_color_name", "selected_color",
                       "selected_color_product_id", "selected_color_paint_code",
                       "recommended_colors", "similar_colors", "last_visualized_image",
                       "roomvo_last_visualization_uri", "new_color_recommendations_flag"]:
                if state.get(key) is not None:
                    state_delta[key] = state[key]
            
            await session_service.append_event(
                session,
                Event(
                    author="paint_agent",
                    invocation_id="build_paint_context",
                    actions=EventActions(state_delta=state_delta)
                )
            )
            logger.info("[BuildPaintContext] State persisted to session service via append_event")
        except Exception as persist_error:
            logger.error(f"[BuildPaintContext] Error persisting state: {persist_error}", exc_info=True)
        
    except Exception as e:
        logger.error(f"[BuildPaintContext] Error in after_agent_callback: {e}", exc_info=True)



async def inject_user_images_callback(
    callback_context: CallbackContext,
    llm_request: LlmRequest
) -> Optional[LlmResponse]:
    """
    Before model callback that:
    1. Injects user-uploaded images into each LLM request
    2. Replaces context placeholders in system instruction with actual state values
    
    Note: Chat history is managed by ADK through session events - no manual injection needed.
    """
    try:
        state = callback_context.state
        
        # Replace placeholders with actual state values so LLM knows current context
        if llm_request.config and llm_request.config.system_instruction:
            system_instruction = llm_request.config.system_instruction
            
            # Get current state values
            user_images = state.get("user_uploaded_images", [])
            selected_color = state.get("selected_color_name", "")
            recommended_colors = state.get("recommended_colors", [])
            selected_product_id = state.get("selected_color_product_id", "")
            
            # Format values for display
            images_str = ", ".join(user_images) if user_images else "(no images uploaded)"
            colors_str = ", ".join([c.get("name", "") for c in recommended_colors]) if recommended_colors else "(no colors recommended yet)"
            selected_str = selected_color if selected_color else "(no color selected)"
            product_id_str = str(selected_product_id) if selected_product_id else "(none)"
            
            # Replace placeholders in system instruction
            updated_instruction = system_instruction.replace("{user_uploaded_images?}", images_str)
            updated_instruction = updated_instruction.replace("{selected_color_name?}", selected_str)
            updated_instruction = updated_instruction.replace("{recommended_colors?}", colors_str)
            updated_instruction = updated_instruction.replace("{selected_color_product_id?}", product_id_str)
            
            llm_request.config.system_instruction = updated_instruction
            logger.info(f"Injected context into system instruction - images: {len(user_images)}, selected: {selected_str}, colors: {len(recommended_colors)}")
        
        # === INJECT IMAGES INTO USER MESSAGE ===
        # Get user uploaded images from session state
        user_images = state.get("user_uploaded_images", [])
        
        if not user_images or not llm_request.contents:
            return None  # No images to inject, proceed normally
        
        # Get the last user message to append images to
        last_content = llm_request.contents[-1]
        if last_content.role != "user":
            return None  # Only inject into user messages
        
        # Check if images are already in the request (avoid duplicates)
        existing_file_uris = set()
        for part in last_content.parts or []:
            if hasattr(part, 'file_data') and part.file_data:
                existing_file_uris.add(part.file_data.file_uri)
            # Also check for inline_data to avoid re-injecting
            if hasattr(part, 'inline_data') and part.inline_data:
                existing_file_uris.add("inline_present")
        
        # Inject each image that's not already present
        images_injected = 0
        for image_uri in user_images:
            if not image_uri or not isinstance(image_uri, str):
                continue
            if image_uri in existing_file_uris or "inline_present" in existing_file_uris:
                continue  # Already in request
            
            # Determine mime type from URI
            mime_type = "image/jpeg"  # Default
            if image_uri.lower().endswith(".png"):
                mime_type = "image/png"
            elif image_uri.lower().endswith(".webp"):
                mime_type = "image/webp"
            
            # Create image part - download GCS image and use inline_data for compatibility
            # (file_data with gs:// URIs only works with Vertex AI, not Google AI API)
            if image_uri.startswith("gs://"):
                try:
                    # Download image bytes from GCS
                    image_bytes = CloudStorageUtils.download_bytes(
                        bucket_name=image_uri.split("/")[2],  # Extract bucket from gs://bucket/path
                        source_blob_name="/".join(image_uri.split("/")[3:])  # Extract path after bucket
                    )
                    image_part = types.Part(
                        inline_data=types.Blob(
                            mime_type=mime_type,
                            data=image_bytes
                        )
                    )
                    logger.info(f"[paint_agent] Downloaded GCS image ({len(image_bytes)} bytes) for LLM injection")
                except Exception as download_error:
                    logger.error(f"[paint_agent] Failed to download GCS image {image_uri}: {download_error}")
                    continue
            else:
                # For non-GCS URIs, skip (they should have been normalized to GCS)
                logger.warning(f"Skipping non-GCS image URI: {image_uri[:50]}...")
                continue
            
            # Append to the last user message
            if last_content.parts is None:
                last_content.parts = []
            last_content.parts.append(image_part)
            images_injected += 1
            logger.info(f"Injected user image into LLM request: {image_uri}")
        
        if images_injected > 0:
            logger.info(f"Total images injected into LLM request: {images_injected}")
        
    except Exception as e:
        logger.error(f"Error in inject_user_images_callback: {e}", exc_info=True)
    
    return None  # Continue with normal LLM call


def create_paint_agent() -> LlmAgent:
    """
    Creates and configures the paint agent.
    This function defines the agent's identity, instructions, and tools.
    The Runner will manage its state and history.
    
    All tools now use explicit FunctionDeclarations for better LLM understanding.
    """
    tool_functions = [
        tools.get_paint_color_catalog_tool,
        tools.set_selected_color_tool,
        tools.visualize_paint_color_tool,
        tools.get_paint_color_products_tool,
        tools.search_homedepot_products_tool,
        # tools.add_to_shopping_list,
        # tools.get_shopping_list,
    ]
    tool_names = [
        getattr(t, "__name__", None) or getattr(t, "name", None) or type(t).__name__
        for t in tool_functions
    ]
    logger.info(
        "[create_paint_agent] start model=%s tools=%s instruction_len=%d",
        config.MODEL_NAME,
        tool_names,
        len(FULL_SYSTEM_PROMPT or ""),
    )
    paint_agent = LlmAgent(
        name="paint_agent",
        model=config.MODEL_NAME,
        instruction=FULL_SYSTEM_PROMPT,
        #description="A specialized agent for assisting with Home Depot paint selection, color visualization, and finding related products.",
        description="""
            Role: Paint product specialist.
            Handles:
            - Paint color selection (undertones, LRV, warm/cool), palettes, matching
            - Sheen selection by surface, coverage/quantity estimates, prep/primer guidance
            - Helping user visualize colors in rooms (conceptually or via supported tools)
            - Recommending paint products related to painting (paint, primer, rollers, tape)
            
            Do NOT handle:
            - General product search outside painting/paint category
            - Non-paint appliances/tools/projects unless directly needed for painting
        """,
        tools=tool_functions,
        before_agent_callback=setup_paint_state_callback,  # Setup state before agent runs
        before_model_callback=inject_user_images_callback,  # Inject images before LLM calls
        after_agent_callback=build_paint_context_callback,  # Build paint context after agent finishes
        planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_budget=0)),
        disallow_transfer_to_parent=True,  # Prevent paint agent from transferring back (matches product_agent)
        disallow_transfer_to_peers=True
    )
    logger.info(
        "[create_paint_agent] created agent=%s planner=%s tool_count=%d",
        paint_agent.name,
        type(paint_agent.planner).__name__,
        len(paint_agent.tools or []),
    )
    return paint_agent
