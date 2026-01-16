"""Refactored tools using ADK memory management and functional API calls.

This module replaces dummy data with real OCC API calls and uses ToolContext
for stateful memory management instead of relying on LLM JSON parsing.
"""

# ruff: noqa: E501

import logging
import os
from datetime import datetime
import re
from typing import Any, Dict

from google.adk.tools import ToolContext

from ..utils import (
    get_order_by_id,
    apply_order_cancellation,
    check_cancel_eligibility,
    search_orders_by_phone,
)

from ..utils.vertex_search_client import search_user_motivations, format_search_results

logger = logging.getLogger(__name__)

VERTEX_SEARCH_LOCATION = 'global'

def _get_vertex_search_engine_id() -> str:
    """Lazily retrieves and validates the Vertex Search Engine ID.
    
    This function defers the environment variable check until runtime rather than
    at import time, allowing the deployment script to set environment variables
    before the tools are actually used.
    
    Returns:
        str: The Vertex AI Search engine ID
        
    Raises:
        RuntimeError: If VERTEX_SEARCH_ENGINE_ID is not set
    """
    engine_id = os.environ.get('VERTEX_SEARCH_ENGINE_ID', None)
    if engine_id is None:
        raise RuntimeError(
            "Environment variable VERTEX_SEARCH_ENGINE_ID must be set to a valid Vertex AI Search engine ID."
        )
    return engine_id


# ==== RAG RETRIEVAL TOOL ====

def get_instructions_for_user_motivation(
    intent: str, customer_motivation: str, tool_context: ToolContext
) -> str:
    """Retrieves customer service resolution guidance using Vertex AI Search.

    IMPORTANT: This retrieves historical resolution patterns and expert guidance that
    may include capabilities beyond our current scope (exchanges, partial credits, etc.).
    Use the guidance creatively - apply the customer service approach and resolution
    patterns while staying within our actual capabilities (order status, cancellations,
    order lookup). Don't ignore guidance that's partially out of scope; find ways to
    help customers using what we CAN do.

    Searches a schema-controlled data store containing enriched customer service
    transcripts with expert analysis, policy guidance, and resolution details.

    Each search result contains 8 fields (ALL retrievable):
    - user_request: Customer's original question/situation
    - expert_primary_intent: Expert's understanding of customer intent
    - summary: Overview of the interaction
    - policy_applied: Which policy was used
    - policy_category: Category of policy
    - policy_details: Detailed policy guidance (RETRIEVABLE ONLY)
    - action_taken: Actions performed to resolve (RETRIEVABLE ONLY)
    - expert_reasoning: Expert's analysis (RETRIEVABLE ONLY)

    The formatted search results are stored in state and injected into system
    instructions to guide the agent throughout the conversation.

    Args:
        intent (str): A high level generic title for the user's intent.
        customer_motivation (str): A brief description of the user's motivation
            for contacting The Home Depot.
        tool_context (ToolContext): ADK ToolContext for state management

    Returns:
        str: Enriched guidance with similar cases showing customer scenarios,
        policies applied, actions taken, and expert reasoning.
        Returns error message if no matches found.
    """
    logger.info('Retrieving instructions using Vertex AI Search (schema-controlled data store)')

    user_request = f"Intent: {intent}, Customer Motivation: {customer_motivation}"

    try:
        # Search for similar cases using Vertex AI Search (schema-controlled data store)
        results = search_user_motivations(
            query=user_request,
            project_id=os.getenv('GOOGLE_CLOUD_PROJECT', 'np-contactctrapps-dev'),
            location=VERTEX_SEARCH_LOCATION,
            engine_id=_get_vertex_search_engine_id(),
            max_results=3
        )

        # Format results for agent consumption (with all 8 enriched fields)
        formatted_response = format_search_results(results)
        logger.info(f'VERTEX AI SEARCH RESPONSE: {formatted_response}')

        # Store in state for system instructions injection
        tool_context.state['search_instructions'] = formatted_response
        tool_context.state['search_query'] = user_request
        tool_context.state['search_intent'] = intent
        tool_context.state['search_motivation'] = customer_motivation
        logger.info(f'Stored search results in state for system instructions injection')

        return formatted_response

    except Exception as e:
        logger.error(f'Error during Vertex AI Search retrieval: {e}')
        error_msg = (
            'SEARCH ERR: Please provide more details '
            'about your reason for contacting The Home Depot so I can assist better.'
        )
        # Store error in state as well
        tool_context.state['search_instructions'] = error_msg
        tool_context.state['search_error'] = str(e)
        return error_msg


# ==== PHONE NUMBER LOOKUP TOOL ====
def _normalize_phone(phone_input: str) -> str:
    """Normalize phone number to 10-digit US format.
    
    Strips all non-digit characters and removes the US country code (+1 or 1)
    if present, returning a standardized 10-digit phone number.
    
    Args:
        phone_input: Phone number in any format
        
    Returns:
        str: Normalized 10-digit phone number (or original digits if not 10/11 digits)
        
    Examples:
        >>> _normalize_phone("(555) 123-4567")
        "5551234567"
        >>> _normalize_phone("555-123-4567")
        "5551234567"
        >>> _normalize_phone("+1 555 123 4567")
        "5551234567"
        >>> _normalize_phone("1-555-123-4567")
        "5551234567"
        >>> _normalize_phone("555.123.4567")
        "5551234567"
    """
    # Extract only digits
    digits = re.sub(r'\D', '', phone_input)
    
    # Handle US country code (1)
    if len(digits) == 11 and digits.startswith('1'):
        digits = digits[1:]
    if len(digits) > 11:
        raise ValueError("Phone number is invalid - too many digits.")
    return digits

def lookup_orders_by_phone(phone_number: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Look up recent orders associated with a phone number.

    This tool helps find orders when the customer doesn't have their order ID.
    Returns a list of recent orders (up to 4) for the customer to identify.

    Args:
        phone_number: Customer's phone number in any format e.g (123) 456-7890, +1 123-456-7890 
        tool_context: ADK ToolContext for state management

    Returns:
        Dict containing list of orders with basic details (order_id, date, items)
    """
    logger.info(f'TOOL USED: lookup_orders_by_phone for {phone_number}')
    logger.info(f"Looking up orders for phone number: {phone_number}")

    try:

        phone_number = _normalize_phone(phone_number)
        # Call API to search orders by phone
        search_results = search_orders_by_phone(phone_number, limit=4)

        orders = search_results.get("orders", [])
        logger.info(f"Found {len(orders)} orders for phone {phone_number}")

        if not orders:
            return {
                "success": False,
                "phone_number": phone_number,
                "orders": [],
                "message": "No orders found for this phone number"
            }

        # Build compact summary of orders
        # NOTE: Phone lookup API returns a different structure than order detail API
        # Phone API: {"orders": [{"orderNumber": "...", "lineItemDescriptions": [...], ...}]}
        order_summaries = []
        for order_data in orders:
            # Phone API returns flat order objects, not nested under "order" key
            order_id = order_data.get("orderNumber", "UNKNOWN")
            order_date = order_data.get("originalOrderDate", "")

            # lineItemDescriptions is an array of strings (not objects)
            line_item_descriptions = order_data.get("lineItemDescriptions", [])

            # Format all items for display
            if len(line_item_descriptions) == 0:
                item_description = "Unknown Item"
            elif len(line_item_descriptions) == 1:
                item_description = line_item_descriptions[0]
            else:
                # Show all items in a list
                item_description = ", ".join(line_item_descriptions)

            # Format date
            order_date_friendly = ""
            if order_date:
                try:
                    from datetime import datetime
                    dt = datetime.fromisoformat(order_date.replace('Z', '+00:00'))
                    order_date_friendly = dt.strftime("%B %d, %Y")
                except Exception as e:
                    logger.warning(f"Date parsing error: {e}")
                    order_date_friendly = order_date

            order_summaries.append({
                "order_id": order_id,
                "date": order_date_friendly,
                "description": item_description,
                "items": line_item_descriptions,  # Store all items
                "item_count": len(line_item_descriptions)
            })

        # Create detailed message for LLM
        if len(order_summaries) == 1:
            order = order_summaries[0]
            message = (
                f"Found 1 order: Order #{order['order_id']}, "
                f"placed on {order['date']}, "
                f"for {order['description']}. "
                
                f"Use check_order_status with order_id '{order['order_id']}' to proceed."
            )
        else:
            order_list = "\n".join([
                f"- Order #{o['order_id']}, {o['date']}, {o['description']}"
                for o in order_summaries
            ])
            message = (
                f"Found {len(order_summaries)} orders:\n{order_list}\n"
                f"Ask customer to identify which order, then use check_order_status with that order_id."
            )

        # Store phone → order IDs mapping (session-scoped, no prefix)
        phone_lookups = tool_context.state.get("phone_lookups", {})
        phone_lookups[phone_number] = [o["order_id"] for o in order_summaries]
        tool_context.state["phone_lookups"] = phone_lookups
        logger.info(f"Stored {len(order_summaries)} order IDs for phone {phone_number} in session state")

        return {
            "success": True,
            "phone_number": phone_number,
            "order_count": len(order_summaries),
            "orders": order_summaries,
            "message": message,
        }

    except Exception as e:
        logger.error(f"Error looking up orders by phone {phone_number}: {e}")
        return {
            "success": False,
            "phone_number": phone_number,
            "error": str(e),
            "message": "Unable to search orders by phone number"
        }


# ==== ORDER STATUS TOOL ====

def check_order_status(order_id: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Check order status and store full details in memory for later use.

    This tool retrieves comprehensive order information including tracking details,
    delivery estimates, item statuses, and zip code. All data is stored in memory.

    IMPORTANT ZIP CODE FLOW:
    After calling this tool, acknowledge you found the order and explain WHY you need
    zip code verification. Be warm and conversational:

    Good: "Great! I found your order for [item]. To make sure I'm speaking with the
    right person, could you verify the zip code on that order?"

    Bad: "What's the zip code?" (too robotic, doesn't explain why)

    CRITICAL: DO NOT reveal any of the following UNTIL AFTER zip code verification:
    - Whether the order CAN be cancelled
    - Whether the order CANNOT be cancelled
    - Detailed order status or delivery information
    - Any information that suggests what actions are available

    Then call verify_zip_code with their response before sharing details or taking action.

    IMPORTANT FOR RESPONSES: The message contains detailed tracking info for reference.
    Share with customers selectively - only provide what's relevant to their question.
    Don't overwhelm them with all tracking or order details unless they specifically ask.

    Args:
        order_id: The order ID to check
        tool_context: ADK ToolContext for state management

    Returns:
        Compact order status summary for LLM with instruction to be selective
    """
    logger.info(f"Checking order status for order: {order_id}")

    try:
        # Get full order data from OCC API
        full_order_data = get_order_by_id(order_id)
        logger.info(f"Retrieved OCC order data for {order_id}")

        # Build compact summary
        order_summary = _build_order_status_summary(full_order_data, order_id)

        # Store ONLY the compact summary in memory (not full API response)
        _store_order_info(tool_context, order_id, order_summary)
        logger.info(f"Stored order {order_id} in session state - Status: {order_summary.get('status')}")

        # Log tracking info if available
        tracking_info = order_summary.get("tracking_info", [])
        if tracking_info:
            logger.info(f"Stored {len(tracking_info)} tracking records for order {order_id}")

        # Return summary to LLM
        return order_summary

    except Exception as e:
        logger.error(f"Error checking order status for {order_id}: {e}")
        return {
            "success": False,
            "order_id": order_id,
            "error": f"Unable to retrieve order status: {str(e)}",
            "message": "Order not found or API error occurred"
        }


def _store_order_info(session_like: Any, order_id: str, order_summary: Dict[str, Any]) -> None:
    """Store essential order information with eligibility in session memory."""
    # Session-scoped state (no prefix)
    orders = session_like.state.get("orders", {})
    orders[order_id] = {
        "order_id": order_summary["order_id"],
        "order_date": order_summary["order_date"],
        "order_date_friendly": order_summary["order_date_friendly"],
        "status": order_summary["status"],
        "all_statuses": order_summary.get("all_statuses", []),
        "has_mixed_statuses": order_summary.get("has_mixed_statuses", False),
        "description": order_summary["description"],
        "items": order_summary.get("items", []),
        "item_count": order_summary.get("item_count", 1),
        "zip_code": order_summary.get("zip_code", "12345"),
        "escalation_risk": order_summary.get("escalation_risk", False),
        "can_cancel": order_summary["can_cancel"],
        "can_return": order_summary["can_return"],
        "in_remorse_period": order_summary["remorse_period"]["in_remorse_period"],
        "tracking_info": order_summary.get("tracking_info", [])  # Store rich tracking data
    }
    session_like.state["orders"] = orders


def _build_order_status_summary(full_data: Dict[str, Any], order_id: str) -> Dict[str, Any]:
    """Build compact order status summary for LLM.

    Extracts only essential fields from the full order data to minimize tokens.
    Includes contextual information for building confirmation recaps.

    Args:
        full_data: Full order data from OCC API
        order_id: The order ID

    Returns:
        Compact summary dict with essential order information
    """
    order = full_data.get("order", {})
    line_items = order.get("lineItems", [])

    # Get ALL line item statuses and check for mixed states
    item_statuses = [item.get("status", "UNKNOWN") for item in line_items]
    item_descriptions = [item.get("description", "Unknown Item") for item in line_items]

    # Check if statuses are mixed across items
    unique_statuses = set(item_statuses)
    has_mixed_statuses = len(unique_statuses) > 1

    # Use first item status for display, but track all
    item_status = item_statuses[0] if item_statuses else "UNKNOWN"

    # Format description - show all items
    if len(item_descriptions) == 0:
        item_description = "Unknown Item"
    elif len(item_descriptions) == 1:
        item_description = item_descriptions[0]
    else:
        item_description = ", ".join(item_descriptions)

    # Determine order-level status and capabilities
    order_date = order.get("originalOrderDate", "")

    # Format date for human-friendly recap
    order_date_friendly = ""
    if order_date:
        try:
            dt = datetime.fromisoformat(order_date.replace('Z', '+00:00'))
            # Format as "earlier today", "yesterday", or specific date
            now = datetime.now(dt.tzinfo)
            days_ago = (now.date() - dt.date()).days

            if days_ago == 0:
                order_date_friendly = "earlier today"
            elif days_ago == 1:
                order_date_friendly = "yesterday"
            else:
                order_date_friendly = dt.strftime("%B %d")  # e.g., "July 14"
        except Exception as e:
            logger.warning(f"Error parsing order date: {e}")
            order_date_friendly = order_date

    # Calculate remorse period (45 minutes from order time)
    in_remorse_period = False
    remorse_minutes_left = 0

    if order_date:
        try:
            order_datetime = datetime.fromisoformat(order_date.replace('Z', '+00:00'))
            now = datetime.now(order_datetime.tzinfo)
            time_since_order = (now - order_datetime).total_seconds() / 60
            in_remorse_period = time_since_order <= 45
            remorse_minutes_left = max(0, int(45 - time_since_order))
        except Exception as e:
            logger.error(f"Error parsing order date: {e}")

    # CANCELLATION ELIGIBILITY: Check via API
    try:
        can_cancel = check_cancel_eligibility(order_id)
        logger.info(f"Order {order_id} cancel eligibility from API: {can_cancel}")
    except Exception as e:
        logger.error(f"Error checking cancel eligibility for {order_id}: {e}")
        # Fallback to False if API call fails
        can_cancel = False

    # Determine if order can be returned (shipped or delivered)
    can_return = item_status in ["CUSTOMER_SHIPPED", "DELIVERED", "SHIPPED"]

    # Extract zip code from order data (top-level field in order object)
    zip_code = order.get("zipCode")
    escalation_risk = order.get("escalationRisk", False)

    # Extract tracking information - prioritize delivery_tracker_tabs (richer data)
    tracking_info = []
    for item in line_items:
        packages = item.get("packages", [])
        for package in packages:
            # Try delivery_tracker_tabs first (has more detailed info)
            delivery_tracker_tabs = package.get("delivery_tracker_tabs", [])
            if delivery_tracker_tabs:
                for tracker in delivery_tracker_tabs:
                    to_address = tracker.get("toAddress", {})
                    status_details = tracker.get("statusDetails", {})
                    est_delivery = tracker.get("estimatedDeliveryWindow", {})

                    tracking_info.append({
                        "tracking_number": tracker.get("trackingNumber"),
                        "delivery_type": tracker.get("deliveryType"),
                        "status": tracker.get("status"),
                        "status_date": status_details.get("date"),
                        "estimated_delivery_date": est_delivery.get("date"),
                        "timeliness": est_delivery.get("timeliness"),
                        "delivery_address": {
                            "street_number": to_address.get("streetNumber"),
                            "street_type": to_address.get("streetType"),
                            "city": to_address.get("city"),
                            "state": to_address.get("state"),
                            "zip": to_address.get("zip"),
                            "first_name": to_address.get("firstName"),
                            "last_name": to_address.get("lastName")
                        },
                        "source": "delivery_tracker_tabs"
                    })
            else:
                # Fall back to tracker_tabs (less detailed)
                tracker_tabs = package.get("tracker_tabs", [])
                for tracker in tracker_tabs:
                    tracking_info.append({
                        "tracking_number": tracker.get("tracking_number"),
                        "type": tracker.get("type"),
                        "delivered": tracker.get("delivered", False),
                        "in_progress": tracker.get("in_progress", False),
                        "is_exception": tracker.get("is_exception", False),
                        "carrier_notes": tracker.get("carrier_notes", []),
                        "source": "tracker_tabs"
                    })

    # Build status message with tracking info if available
    # INSTRUCTION: Include guidance for LLM to be concise with customers
    status_message = f"[INSTRUCTION: Share only what's relevant to the customer's question - don't dump all details unless asked]\n\n"
    status_message += f"Order {order_id}, placed {order_date_friendly}, status: {item_status}."

    if tracking_info:
        # Add rich tracking details from delivery_tracker_tabs or basic from tracker_tabs
        for idx, track in enumerate(tracking_info):
            source = track.get("source")
            tracking_num = track.get("tracking_number", "N/A")

            if source == "delivery_tracker_tabs":
                # Rich data available
                delivery_status = track.get("status", "UNKNOWN")
                est_delivery_date = track.get("estimated_delivery_date")
                timeliness = track.get("timeliness")
                delivery_address = track.get("delivery_address", {})
                city = delivery_address.get("city", "")
                state = delivery_address.get("state", "")

                # Build detailed message
                item_name = item_descriptions[idx] if idx < len(item_descriptions) else "Item"
                status_message += f"\n  • {item_name}: Tracking #{tracking_num}, {delivery_status}"

                if est_delivery_date:
                    # Parse and format delivery date
                    try:
                        delivery_dt = datetime.fromisoformat(est_delivery_date.replace('Z', '+00:00'))
                        formatted_date = delivery_dt.strftime("%B %d")
                        status_message += f", estimated delivery {formatted_date}"
                    except:
                        status_message += f", estimated delivery {est_delivery_date}"

                if timeliness:
                    status_message += f" ({timeliness})"

                if city and state:
                    status_message += f", to {city}, {state}"

            else:
                # Basic tracker_tabs data
                delivered = track.get("delivered", False)
                in_progress = track.get("in_progress", False)
                is_exception = track.get("is_exception", False)

                if delivered:
                    status_message += f"\n  • Tracking #{tracking_num}: DELIVERED"
                elif is_exception:
                    status_message += f"\n  • Tracking #{tracking_num}: EXCEPTION (check carrier notes)"
                elif in_progress:
                    status_message += f"\n  • Tracking #{tracking_num}: IN TRANSIT"
                else:
                    status_message += f"\n  • Tracking #{tracking_num} available"

    if escalation_risk:
        status_message += "\n⚠️ NOTE: This order is flagged for escalation risk."

    status_message += "\n\nFull order details stored in memory. Share selectively based on customer need."

    return {
        "order_id": order_id,
        "order_date": order_date,
        "order_date_friendly": order_date_friendly,  # For confirmation recaps
        "status": item_status,
        "all_statuses": item_statuses,  # Track all line item statuses
        "has_mixed_statuses": has_mixed_statuses,
        "description": item_description,
        "items": item_descriptions,  # All individual items for multi-line orders
        "item_count": len(item_descriptions),
        "zip_code": zip_code,  # Extracted from delivery address (None if not available)
        "escalation_risk": escalation_risk,  # Escalation flag
        "tracking_info": tracking_info,  # Tracking details (delivery_tracker_tabs or tracker_tabs)
        "has_tracking": len(tracking_info) > 0,  # Flag for LLM
        "remorse_period": {
            "in_remorse_period": in_remorse_period,
            "minutes_left": remorse_minutes_left,
            "can_self_cancel": in_remorse_period,
        },
        "can_cancel": can_cancel,
        "can_return": can_return,
        "message": status_message,
        "confirmation_recap": f"order {order_id}, placed {order_date_friendly}, for {item_description}"
    }


def _get_stored_order_info(session_like: Any, order_id: str) -> Dict[str, Any]:
    """Retrieve stored order information from session."""
    orders = session_like.state.get("orders", {})

    if order_id not in orders:
        raise ValueError(
            f"Order {order_id} not in memory. Call check_order_status first."
        )

    return orders[order_id]


# ==== ZIP CODE VERIFICATION TOOL ====

def verify_zip_code(order_id: str, zip_code: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Verify customer's zip code against stored order information.

    Use this after check_order_status to verify customer identity. After acknowledging
    you found their order, explain you need to verify their zip code to confirm identity,
    then call this tool with their response.

    Once verified successfully, the order is marked and you don't need to ask again.

    Args:
        order_id: The order ID to verify against
        zip_code: The zip code provided by the customer
        tool_context: ADK ToolContext for state management

    Returns:
        Dict with verification status and messaging
    """
    logger.info(f"TOOL USED: verify_zip_code for order {order_id}")

    try:
        # Retrieve stored order info
        stored_order = _get_stored_order_info(tool_context, order_id)
        stored_zip = stored_order.get("zip_code")
        item_description = stored_order.get("description", "your order")

        # Check if already verified
        if stored_order.get("zip_verified"):
            logger.info(f"Order {order_id} zip already verified previously")
            return {
                "success": True,
                "verified": True,
                "already_verified": True,
                "order_id": order_id,
                "message": f"Zip code already verified for {item_description}."
            }

        # Verify zip code
        if zip_code == stored_zip:
            logger.info(f"Zip code verified successfully for order {order_id}")

            # Mark as verified in state
            orders = tool_context.state.get("orders", {})
            if order_id in orders:
                orders = dict(orders)
                orders[order_id] = dict(orders[order_id])
                orders[order_id]["zip_verified"] = True
                orders[order_id]["verified_zip"] = zip_code
                tool_context.state["orders"] = orders

            return {
                "success": True,
                "verified": True,
                "order_id": order_id,
                "product": {"name": item_description},
                "message": f"Perfect! Zip code verified for {item_description}."
            }
        else:
            logger.warning(f"Zip code verification failed for order {order_id}")
            return {
                "success": False,
                "verified": False,
                "order_id": order_id,
                "product": {"name": item_description},
                "message": "The zip code you provided doesn't match our records. Please double-check and try again."
            }

    except ValueError as e:
        return {
            "success": False,
            "verified": False,
            "order_id": order_id,
            "error": str(e),
            "message": "Please check order status before verifying zip code"
        }
    except Exception as e:
        logger.error(f"Error verifying zip code for order {order_id}: {e}")
        return {
            "success": False,
            "verified": False,
            "order_id": order_id,
            "error": str(e),
            "message": "An error occurred during zip code verification"
        }


# ==== ORDER CANCELLATION TOOL ====

def cancel_order(order_id: str, zip_code: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Cancel an order. Requires check_order_status called first.

    IMPORTANT: Ask the customer for their zip code before calling this tool.
    The zip code is validated against the order's stored zip for verification.

    Args:
        order_id: The order ID to cancel
        zip_code: Customer's zip code for verification
        tool_context: ADK ToolContext for state management

    Returns:
        Cancellation status and refund information
    """
    logger.info(f"Attempting to cancel order: {order_id}")

    try:
        # Retrieve stored order info from memory
        stored_order = _get_stored_order_info(tool_context, order_id)

        # Get order details from lean storage (already validated & calculated)
        item_status = stored_order.get("status")
        all_statuses = stored_order.get("all_statuses", [item_status])
        has_mixed_statuses = stored_order.get("has_mixed_statuses", False)
        item_description = stored_order.get("description")
        in_remorse_period = stored_order.get("in_remorse_period", False)
        can_cancel = stored_order.get("can_cancel", False)
        stored_zip = stored_order.get("zip_code")

        # ZIP CODE VALIDATION (serves as confirmation)
        if zip_code != stored_zip:
            logger.warning(f"Zip code verification failed for order {order_id}")
            return {
                "success": False,
                "order_id": order_id,
                "product": {"name": item_description},
                "status": "VERIFICATION_FAILED",
                "message": f"Zip code verification failed. Unable to proceed with cancellation. Please verify the customer's zip code."
            }

        logger.info(f"Zip code verified for order {order_id}")

        # Status validation check before API call
        if not can_cancel:
            # Build helpful error message based on status
            if has_mixed_statuses:
                status_msg = f"mixed statuses ({', '.join(set(all_statuses))})"
            else:
                status_msg = f"status is {item_status}"

            return {
                "success": False,
                "order_id": order_id,
                "product": {"name": item_description},
                "status": "CANCELLATION_FAILED",
                "message": f"Unable to cancel order - {status_msg}. Orders must have cancellable status (IN_PROCESS, CUSTOMER_SHIPPED, etc.)"
            }

        # Call OCC cancellation API
        logger.info(f"Calling OCC cancellation API for order {order_id}...")
        cancellation_result = apply_order_cancellation(order_id)
        cancellation_type = cancellation_result  # "AUTO" or "MANUAL"
        logger.info(f"Order {order_id} cancelled successfully - Type: {cancellation_type}")

        # Update stored order with action result (session-scoped state)
        orders = tool_context.state.get("orders", {})
        if order_id in orders:
            orders[order_id]["last_action"] = {
                "type": "cancel",
                "result": "success",
                "cancellation_type": cancellation_type,
                "in_remorse_period": in_remorse_period
            }
            tool_context.state["orders"] = orders
            logger.info(f"Updated order {order_id} state with cancellation result")

        if in_remorse_period:
            message = f"Order for {item_description} instantly cancelled (remorse period). Cancellation type: {cancellation_type}"
            refund_speed = "1-2 business days"
        else:
            message = f"Order for {item_description} cancelled. Cancellation type: {cancellation_type}"
            refund_speed = "3-5 business days"

        return {
            "success": True,
            "order_id": order_id,
            "product": {"name": item_description},
            "status": "CANCELLED",
            "cancellation_type": cancellation_type,
            "in_remorse_period": in_remorse_period,
            "refund_speed": refund_speed,
            "message": message
        }

    except ValueError as e:
        return {
            "success": False,
            "order_id": order_id,
            "error": str(e),
            "message": "Please check order status before attempting cancellation"
        }
    except Exception as e:
        logger.error(f"Error cancelling order {order_id}: {e}")
        return {
            "success": False,
            "order_id": order_id,
            "error": str(e),
            "message": "Cancellation API error occurred"
        }


# ==== RETURN INITIATION TOOL ====

def verify_return_eligibility(
    order_id: str, zip_code: str, reason: str = "Customer Choice Buyer Remorse", tool_context: ToolContext = None
) -> Dict[str, Any]:
    """Verify return eligibility using Returns API (returns-adk approach).

    Uses stored aggregate order data and calls return-resolution-verify-auth API
    to determine eligibility. The API makes the final determination - we don't
    pre-check boolean flags. Requires check_order_status called first.

    IMPORTANT: You must ask the customer for their zip code to confirm and verify the return.
    This serves as both identity verification and return confirmation.

    This tool:
    1. Validates that order status was checked first (aggregate data in memory)
    2. Validates zip code against stored order
    3. Retrieves stored aggregate order data (no duplicate API call)
    4. Calls return-resolution-verify-auth API to verify eligibility
    5. Stores resolution response in memory for create_return tool
    6. Returns eligibility status, return methods, and resolution details

    Args:
        order_id: The order ID to verify for return
        zip_code: Customer's zip code for verification (acts as confirmation)
        reason: Reason for the return (e.g., "damaged", "Customer Choice Buyer Remorse")
        tool_context: ADK ToolContext for state management

    Returns:
        Return eligibility and resolution information
    """
    logger.info(f'TOOL USED: verify_return_eligibility for order {order_id}, reason: {reason}')

    try:
        # First, check if order info exists (from check_order_status)
        stored_order = _get_stored_order_info(tool_context, order_id)

        # Get order details from lean storage
        item_description = stored_order.get("description")
        stored_zip = stored_order.get("zip_code")

        # ZIP CODE VALIDATION (serves as confirmation)
        if zip_code != stored_zip:
            return {
                "success": False,
                "order_id": order_id,
                "product": {"name": item_description},
                "status": "VERIFICATION_FAILED",
                "message": f"Zip code verification failed. Unable to proceed with return. Please verify the customer's zip code."
            }

        # NOTE: Following returns-adk approach - we don't pre-check eligibility flags
        # The return-resolution-verify-auth API will determine eligibility

        # Import Returns API utilities
        from ..utils.returns_api_client import verify_return_authorization, get_returns_order_details
        from ..utils.return_resolution_verify_auth_mapper import (
            transform_order_info_to_payload
        )

        # Fetch aggregate order data from Returns API for return processing
        # Note: This is separate from OCC order status - Returns API provides return-specific data
        logger.info(f"Fetching aggregate order data from Returns API for {order_id}...")
        try:
            returns_order_data = get_returns_order_details(order_id, tool_context)
            logger.info(f"Retrieved Returns API aggregate data for {order_id}")
        except Exception as e:
            logger.warning(f"Could not fetch Returns API data for {order_id}: {e}")
            return {
                'success': False,
                'order_id': order_id,
                'error': f'Returns API unavailable: {str(e)}',
                'message': 'Unable to process return at this time. The order may not be eligible for return yet.'
            }

        # Store Returns API order data in session state (different key than OCC data)
        # ADK-compliant: Update individual state keys directly
        tool_context.state["returns_order_info_full"] = returns_order_data
        tool_context.state["return_reason"] = reason
        tool_context.state["verified_zip_code"] = zip_code
        logger.info(f"Stored Returns API order details for {order_id} in session state")

        # No additional validation needed - we already checked return_eligible_any_line above
        # The aggregate API provides clear boolean flags at the order level

        # Transform to return resolution verify auth payload
        verify_payload = transform_order_info_to_payload(returns_order_data)

        # Call return resolution verify auth API
        logger.info(f"Calling return resolution verify auth API for order {order_id}...")
        resolution_response = verify_return_authorization(verify_payload, tool_context)

        # Store resolution response
        # ADK-compliant: Update individual state key directly
        tool_context.state["return_resolution_response"] = resolution_response
        logger.info(f"Stored return resolution response for {order_id} in session state")

        # Extract key information from resolution response
        resolution_list = resolution_response.get("resolutionResponses", [])
        verify_auth_resp = resolution_response.get("verifyAuthResponse", {})

        if not resolution_list:
            return {
                'success': False,
                'order_id': order_id,
                'product': {"name": item_description},
                'message': f'This order cannot be returned at this time. No resolution options are available.',
                'status': 'RETURN_NOT_ELIGIBLE'
            }

        # CHECK AUTHORIZATION ACTION - this is critical!
        auth_action = verify_auth_resp.get("action", "")
        if auth_action != "APPROVED":
            # Return was NOT approved by the API
            logger.warning(f"Return authorization not approved for {order_id}. Action: {auth_action}")
            return {
                'success': False,
                'order_id': order_id,
                'product': {"name": item_description},
                'status': 'RETURN_NOT_APPROVED',
                'auth_action': auth_action,
                'message': f'This order is not eligible for return. The return authorization was not approved.'
            }

        first_resolution = resolution_list[0]
        resolution_data = first_resolution.get("resolutionResponse", {})
        disposition = resolution_data.get("disposition", {})

        # Update stored order with verification result (only if APPROVED)
        # ADK-compliant: Create new dicts to trigger stateDelta
        orders = tool_context.state.get("orders", {})
        if order_id in orders:
            orders = dict(orders)  # Create new orders dict
            orders[order_id] = dict(orders[order_id])  # Create new order dict
            orders[order_id]["return_verified"] = True
            orders[order_id]["return_approved"] = True  # Track approval status
            orders[order_id]["auth_action"] = auth_action
            tool_context.state["orders"] = orders
            logger.info(f"Updated order {order_id} with return approval status: {auth_action}")

        # Extract return method details
        show_customer_dropoff = first_resolution.get("showCustomerDropoff", False)
        should_do_shipping = first_resolution.get("shouldDoShipping", True)
        hazmat = first_resolution.get("hazmat", False)

        disposition_text = disposition.get("dispositionText", "")

        # Build message - ask customer preference if multiple options available
        message = f'Good news! The return has been approved for {item_description}. '

        if should_do_shipping and show_customer_dropoff:
            # Multiple options - ask customer preference
            message += 'You can either ship it back or drop it off at a Home Depot store. Which would you prefer?'
        elif should_do_shipping:
            # Shipping only
            message += 'You\'ll need to ship it back. Ready to create the return label?'
        elif show_customer_dropoff:
            # Drop-off only
            message += 'You can drop it off at a Home Depot store. Ready to create the return?'
        else:
            # No specific method indicated
            message += 'Ready to create the return when you\'re ready.'

        # Build response (only for APPROVED returns)
        return {
            'success': True,
            'order_id': order_id,
            'product': {"name": item_description},
            'status': 'RETURN_APPROVED',
            'eligibility_verified': True,
            'zip_code_verified': True,
            'auth_action': auth_action,
            'return_method_available': show_customer_dropoff,
            'shipping_required': should_do_shipping,
            'hazmat': hazmat,
            'disposition': {
                'code': disposition.get("dispositionCd"),
                'description': disposition_text
            },
            'auth_transaction_id': verify_auth_resp.get("authTransactionId"),
            'message': message
        }

    except ValueError as e:
        return {
            'success': False,
            'order_id': order_id,
            'error': str(e),
            'message': 'Please check order status before verifying return eligibility'
        }
    except Exception as e:
        logger.error(f"Error verifying return eligibility for order {order_id}: {e}", exc_info=True)
        return {
            'success': False,
            'order_id': order_id,
            'error': str(e),
            'message': 'Return verification error occurred'
        }


def create_return(order_id: str, tool_context: ToolContext = None) -> Dict[str, Any]:
    """Create the actual return after verification.

    This tool:
    1. Retrieves Returns API order data and resolution response from memory
    2. Transforms data using create_return_mapper
    3. Calls create-return API
    4. Returns tracking number and confirmation

    Args:
        order_id: The order ID to create return for
        tool_context: ADK ToolContext for state management

    Returns:
        Return creation confirmation with tracking details
    """
    logger.info(f'TOOL USED: create_return for order {order_id}')
    logger.info(f"Creating return for order: {order_id}")

    try:
        # Validate that verify_return_eligibility was called first
        returns_order_data = tool_context.state.get("returns_order_info_full")
        resolution_response = tool_context.state.get("return_resolution_response")
        verified_zip = tool_context.state.get("verified_zip_code")
        logger.info(f"Retrieved return data from session state for order {order_id}")

        # Validate stored order
        stored_order = _get_stored_order_info(tool_context, order_id)
        item_description = stored_order.get("description", "Unknown Item")

        if not returns_order_data:
            return {
                'success': False,
                'order_id': order_id,
                'error': 'No Returns API order data found in session',
                'message': 'Please call verify_return_eligibility first before creating return'
            }

        if not resolution_response:
            return {
                'success': False,
                'order_id': order_id,
                'error': 'No return resolution data found in session',
                'message': 'Please call verify_return_eligibility first before creating return'
            }

        if not verified_zip:
            return {
                'success': False,
                'order_id': order_id,
                'error': 'Zip code not verified',
                'message': 'Please verify return eligibility with zip code before creating return'
            }

        # CRITICAL CHECK: Verify the return was actually APPROVED
        return_approved = stored_order.get("return_approved", False)
        auth_action = stored_order.get("auth_action", "")

        if not return_approved or auth_action != "APPROVED":
            logger.error(f"Attempted to create return for {order_id} but return was not approved. Action: {auth_action}")
            return {
                'success': False,
                'order_id': order_id,
                'product': {"name": item_description},
                'error': 'Return not approved',
                'message': f'Cannot create return - the return authorization was not approved for this order. Please verify return eligibility first.'
            }

        # Import create return utilities
        from ..utils.returns_api_client import create_return_request
        from ..utils.create_return_mapper import transform_to_create_return_payload

        # Transform to create return payload
        logger.info(f"Transforming data to create return payload for order {order_id}...")
        create_payload = transform_to_create_return_payload(
            returns_order_data,
            resolution_response
        )

        # Call create return API
        logger.info(f"Calling create return API for order {order_id}...")
        logger.info(f"Creating return label and processing refund authorization...")
        create_response = create_return_request(create_payload, tool_context)
        logger.info(f"Return created successfully for order {order_id}")

        # Store create return response
        # ADK-compliant: Update individual state key directly
        tool_context.state["create_return_response"] = create_response
        logger.info(f"Stored create return response for order {order_id} in session state")

        # Extract key information
        order_lines = create_response.get("orderLines", [])
        first_line = order_lines[0] if order_lines else {}

        tracking_number = first_line.get("trackingNumber", "N/A")
        carrier = first_line.get("carrier", "N/A")
        return_reference = create_response.get("extnReturnOrderReference", "N/A")
        pickup_or_dropoff = first_line.get("pickOrDropOff", "CustomerDropOff")

        # Get product description from stored data
        item_description = stored_order.get("description", "Unknown Item")

        # Determine return method for messaging
        is_shipping = pickup_or_dropoff == "CustomerDropOff" and tracking_number != "N/A"

        # Update stored order with return creation result
        # ADK-compliant: Create new dicts to trigger stateDelta
        orders = tool_context.state.get("orders", {})
        if order_id in orders:
            orders = dict(orders)  # Create new orders dict
            orders[order_id] = dict(orders[order_id])  # Create new order dict
            orders[order_id]["last_action"] = {
                "type": "return",
                "result": "success",
                "tracking_number": tracking_number,
                "return_reference": return_reference
            }
            tool_context.state["orders"] = orders
            logger.info(f"Updated order {order_id} state with return creation result")

        # Build appropriate message based on return method
        if is_shipping:
            message = (
                f'All set! Your return has been created. '
                f'You\'ll need to ship the {item_description} back using {carrier}. '
                f'Your return reference number is {return_reference} and the shipping label tracking number is {tracking_number}. '
                f'You\'ll receive a prepaid shipping label and detailed instructions via email shortly.'
            )
        else:
            message = (
                f'All set! Your return has been created. '
                f'Return reference number: {return_reference}. '
                f'You\'ll receive detailed instructions via email shortly on how to complete the return.'
            )

        return {
            'success': True,
            'order_id': order_id,
            'product': {"name": item_description},
            'status': 'RETURN_CREATED',
            'return_reference': return_reference,
            'tracking_number': tracking_number,
            'carrier': carrier,
            'pickup_or_dropoff': pickup_or_dropoff,
            'is_shipping': is_shipping,
            'message': message
        }

    except ValueError as e:
        return {
            'success': False,
            'order_id': order_id,
            'error': str(e),
            'message': 'Please verify return eligibility before creating return'
        }
    except Exception as e:
        logger.error(f"Error creating return for order {order_id}: {e}", exc_info=True)
        return {
            'success': False,
            'order_id': order_id,
            'error': str(e),
            'message': 'Return creation error occurred'
        }


# ==== END OF TOOLS ====
# Note: Qdrant RAG functions removed - now using Vertex AI Search (see vertex_search_client.py)
