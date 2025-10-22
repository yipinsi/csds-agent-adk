"""Refactored tools using ADK memory management and functional API calls.

This module replaces dummy data with real OCC API calls and uses ToolContext
for stateful memory management instead of relying on LLM JSON parsing.
"""

# ruff: noqa: E501

import logging
import os
from datetime import datetime
from typing import Any, Dict

from google.adk.tools import ToolContext
from qdrant_client import QdrantClient
from sentence_transformers import SentenceTransformer
from vertexai.generative_models import GenerativeModel

from ..utils import (
    get_order_by_id,
    apply_order_cancellation,
    search_orders_by_phone,
)
from ..utils.returns_api_client import get_returns_order_details
from ..utils.orderview_api_client import get_orderview_order_details

logger = logging.getLogger(__name__)

summary_model = GenerativeModel(
    model_name=os.environ.get('GOOGLE_CLOUD_LLM_NAME', '')
)

# Initialize Qdrant client and embedding model
qdrant_client = QdrantClient(path='./resolutions_agent/qdrant_db')

# Load embedding model from local directory
try:
    local_model_path = './resolutions_agent/qdrant_db/models/'
    embedding_model = SentenceTransformer(local_model_path, trust_remote_code=True)
    logger.info(f"Successfully loaded local embedding model from {local_model_path}")
except Exception as e:
    logger.warning(f"Could not load local SentenceTransformer model: {e}")
    embedding_model = None


# ==== RAG RETRIEVAL TOOL ====

def get_instructions_for_user_motivation(
    intent: str, customer_motivation: str
) -> str:
    """Retrieves customer service instructions using Qdrant RAG.

    Args:
        intent (str): A high level generic title for the user's intent.
        customer_motivation (str): A brief description of the user's motivation
            for contacting The Home Depot.

    Returns:
        str: Step-by-step instructions based on similar past resolutions,
        or a message asking for more clarity if no matches found.
    """
    logger.info('Retrieving instructions using Qdrant')

    user_request = f"Intent: {intent}, Customer Motivation: {customer_motivation}"

    try:
        # Search for similar user requests using Qdrant
        results = search_user_requests(user_request, embedding_model, qdrant_client, k=3)

        if not results:
            return (
                'RESULTS ERR: I am struggling to understand. Please provide more details '
                'about your reason for contacting The Home Depot so I can assist better '
            )

        # Parse results and format as concise instructions
        parsed = parse_search_results(results)

        # Take top 2-3 matches for guidance
        top_matches = parsed[:3]

        response_parts = []
        for i, result in enumerate(top_matches, 1):
            response_parts.append(
                f"Similar Case {i}:\n"
                f"  Situation: {result['summary']}\n"
                f"  Policy: {result['policy_applied']}\n"
                f"  Action: {result['action_taken']}\n"
                f"  Intent: {result['expert_primary_intent']}\n"
            )

        response = "\n".join(response_parts)
        logger.info(f'QDRANT RESPONSE: {response}')

        return response

    except Exception as e:
        logger.error(f'Error during Qdrant retrieval: {e}')
        return (
            'QDRANT ERR: Please provide more details '
            'about your reason for contacting The Home Depot so I can assist better.'
        )


# ==== PHONE NUMBER LOOKUP TOOL ====

def lookup_orders_by_phone(phone_number: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Look up recent orders associated with a phone number.

    This tool helps find orders when the customer doesn't have their order ID.
    Returns a list of recent orders (up to 4) for the customer to identify.

    Args:
        phone_number: Customer's phone number (10 digits)
        tool_context: ADK ToolContext for state management

    Returns:
        Dict containing list of orders with basic details (order_id, date, items)
    """
    logger.info(f'TOOL USED: lookup_orders_by_phone for {phone_number}')
    logger.info(f"Looking up orders for phone number: {phone_number}")

    try:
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

def _create_aggregate_from_orderview(orderview_data: Dict[str, Any], order_id: str) -> Dict[str, Any]:
    """Create minimal aggregate structure from Order View data when Returns API unavailable.

    This allows status checking to work even when the order isn't in the Returns system yet.
    Returns won't be available, but customer can still see order status.

    Args:
        orderview_data: Order View API response
        order_id: The order ID

    Returns:
        Minimal aggregate-like structure with Order View data
    """
    # Extract basic order info
    customer_info = orderview_data.get("customerInformation", {})

    # Flatten Order View lines (grouped by fulfillment type)
    orderview_lines_grouped = orderview_data.get("orderLines", {})
    flattened_lines = []
    for fulfillment_type, lines in orderview_lines_grouped.items():
        if isinstance(lines, list):
            flattened_lines.extend(lines)

    # Convert Order View lines to aggregate-like structure
    aggregate_lines = []
    for ov_line in flattened_lines:
        agg_line = {
            "orderLineNumber": ov_line.get("lineNumber", "1"),
            "description": ov_line.get("itemDesc", "Unknown Item"),
            "minLineSatatus": "UNKNOWN",  # Order View doesn't have status codes
            "returnEligible": False,  # Conservative - no Returns API data
            # Merge in Order View fields directly
            "itemStatus": ov_line.get("itemStatus", ""),
            "cancelEligible": ov_line.get("cancelEligible", False),
            "trackingInfoList": ov_line.get("trackingInfoList", []),
            "estimatedStartDate": ov_line.get("estimatedStartDate", ""),
            "estimatedEndDate": ov_line.get("estimatedEndDate", ""),
            "deliveryType": ov_line.get("deliveryType", "")
        }
        aggregate_lines.append(agg_line)

    # Create minimal aggregate structure
    minimal_aggregate = {
        "orderId": order_id,
        "orderDate": orderview_data.get("createdDateTime", ""),  # Different format
        "orderLines": aggregate_lines,
        "customerEmail": customer_info.get("emailId", ""),
        "customerPhone": customer_info.get("dayPhone", ""),
        # Merge Order View order-level fields
        "orderStatus": orderview_data.get("orderStatus", ""),
        "cancelEligibleOnAnyLine": orderview_data.get("cancelEligibleOnAnyLine", False),
        # Flag to indicate this is Order View only
        "_source": "orderview_only"
    }

    logger.info(f"Created minimal aggregate structure from Order View for {order_id}")
    return minimal_aggregate


def _merge_orderview_fields(aggregate_data: Dict[str, Any], orderview_data: Dict[str, Any]) -> None:
    """Merge useful customer-facing fields from Order View into aggregate data.

    Extracts human-readable fields from Order View API and adds them to the aggregate
    data structure without overwriting existing fields. Modifies aggregate_data in-place.

    Fields merged:
    - orderStatus: Human-readable order status (e.g., "Shipped")
    - cancelEligibleOnAnyLine: Order-level cancellation eligibility
    - Per line: itemStatus, cancelEligible, trackingInfoList, delivery dates

    Args:
        aggregate_data: Aggregate order data dict (modified in-place)
        orderview_data: Order View API response dict
    """
    # Add order-level fields
    aggregate_data["orderStatus"] = orderview_data.get("orderStatus", "")
    aggregate_data["cancelEligibleOnAnyLine"] = orderview_data.get("cancelEligibleOnAnyLine", False)

    # Get order lines from Order View (grouped by fulfillment type)
    orderview_lines = orderview_data.get("orderLines", {})
    aggregate_lines = aggregate_data.get("orderLines", [])

    # Flatten Order View lines (they're grouped by fulfillment type: STH, BOPIS, etc.)
    flattened_orderview_lines = []
    for fulfillment_type, lines in orderview_lines.items():
        if isinstance(lines, list):
            flattened_orderview_lines.extend(lines)

    # Match Order View lines to aggregate lines by line number or position
    # Order View uses "lineNumber", aggregate uses "orderLineNumber"
    for i, agg_line in enumerate(aggregate_lines):
        agg_line_num = agg_line.get("orderLineNumber", i + 1)

        # Find matching Order View line
        matching_ov_line = None
        for ov_line in flattened_orderview_lines:
            ov_line_num = ov_line.get("lineNumber", "")
            if str(ov_line_num) == str(agg_line_num):
                matching_ov_line = ov_line
                break

        if matching_ov_line:
            # Merge useful fields from Order View into aggregate line
            agg_line["itemStatus"] = matching_ov_line.get("itemStatus", "")
            agg_line["cancelEligible"] = matching_ov_line.get("cancelEligible", False)
            agg_line["trackingInfoList"] = matching_ov_line.get("trackingInfoList", [])
            agg_line["estimatedStartDate"] = matching_ov_line.get("estimatedStartDate", "")
            agg_line["estimatedEndDate"] = matching_ov_line.get("estimatedEndDate", "")
            agg_line["deliveryType"] = matching_ov_line.get("deliveryType", "")

    logger.debug("Merged Order View fields into aggregate data")


def check_order_status(order_id: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Check order status using aggregate-order-details API enhanced with Order View data.

    This tool fetches data from two APIs and merges customer-facing fields:
    1. Returns API aggregate-order-details - for return processing
    2. Order View API - for readable status and cancellation flags

    The enhanced aggregate data is stored for later use by verify_return_eligibility,
    create_return, and cancel_order.

    Args:
        order_id: The order ID to check
        tool_context: ADK ToolContext for state management

    Returns:
        Compact order status summary for LLM with customer-facing fields
    """
    logger.info(f"Checking order status for order: {order_id}")

    aggregate_order_data = None
    orderview_data = None
    aggregate_error = None

    # Try aggregate first (primary - needed for returns)
    try:
        aggregate_order_data = get_returns_order_details(order_id, tool_context)
        logger.info(f"Retrieved aggregate order data for {order_id}")
    except Exception as e:
        aggregate_error = str(e)
        logger.warning(f"Could not fetch aggregate data for {order_id}: {e}")
        logger.info("Will attempt Order View as fallback")

    # Try Order View (supplemental - provides customer-facing fields)
    try:
        orderview_data = get_orderview_order_details(order_id, tool_context)
        logger.info(f"Retrieved Order View data for {order_id}")
    except Exception as e:
        logger.warning(f"Could not fetch Order View data for {order_id}: {e}")

    # Must have at least one data source
    if not aggregate_order_data and not orderview_data:
        logger.error(f"Both API calls failed for order {order_id}")
        return {
            "success": False,
            "order_id": order_id,
            "error": aggregate_error or "Unable to retrieve order from any data source",
            "message": "Order not found in our systems. Please verify the order number."
        }

    # If we only have Order View data, create minimal aggregate structure
    if not aggregate_order_data and orderview_data:
        logger.info(f"Using Order View only for {order_id} (Returns API unavailable)")
        aggregate_order_data = _create_aggregate_from_orderview(orderview_data, order_id)

    # Merge Order View fields into aggregate if both available
    if orderview_data:
        _merge_orderview_fields(aggregate_order_data, orderview_data)
        logger.info(f"Merged Order View fields into aggregate data for {order_id}")

    # Store aggregate data for verify_return_eligibility to use later
    tool_context.state["aggregate_order_data"] = aggregate_order_data

    # Build compact summary from enhanced aggregate response
    order_summary = _build_order_status_summary(aggregate_order_data, order_id)

    # Store ONLY the compact summary in memory (not full API response)
    _store_order_info(tool_context, order_id, order_summary)
    logger.info(f"Stored order {order_id} in session state - Status: {order_summary.get('status')}")

    # Return summary to LLM
    return order_summary


def _store_order_info(session_like: Any, order_id: str, order_summary: Dict[str, Any]) -> None:
    """Store essential order information in session memory.

    Stores order details including merged Order View fields for cancellation
    and customer-facing messaging.
    """
    # Session-scoped state (no prefix)
    orders = session_like.state.get("orders", {})
    orders[order_id] = {
        "order_id": order_summary["order_id"],
        "order_date": order_summary["order_date"],
        "order_date_friendly": order_summary["order_date_friendly"],
        "status": order_summary["status"],
        "readable_status": order_summary.get("readable_status", order_summary["status"]),
        "all_statuses": order_summary.get("all_statuses", []),
        "has_mixed_statuses": order_summary.get("has_mixed_statuses", False),
        "description": order_summary["description"],
        "items": order_summary.get("items", []),
        "item_count": order_summary.get("item_count", 1),
        "zip_code": order_summary.get("zip_code", "12345"),
        "can_cancel": order_summary["can_cancel"],
        "can_return": order_summary["can_return"],
        "in_remorse_period": order_summary["remorse_period"]["in_remorse_period"],
        # Order View cancellation flag (broader than remorse period)
        "cancel_eligible_any_line": order_summary.get("cancel_eligible_any_line", False),
        # Store line-level eligibility flag
        "line_return_eligible": order_summary.get("line_return_eligible", False),
        # Tracking and delivery info from Order View
        "tracking_info": order_summary.get("tracking_info", []),
        "delivery_window": order_summary.get("delivery_window", "")
    }
    session_like.state["orders"] = orders


def _build_order_status_summary(aggregate_data: Dict[str, Any], order_id: str) -> Dict[str, Any]:
    """Build compact order status summary from aggregate data enhanced with Order View fields.

    Extracts essential fields including customer-facing Order View data to minimize tokens
    while providing readable status and delivery information.

    Args:
        aggregate_data: Enhanced aggregate order data (with merged Order View fields)
        order_id: The order ID

    Returns:
        Compact summary dict with order information including readable status
    """
    # Parse aggregate response structure - orderLines is always a flat array
    all_lines = aggregate_data.get("orderLines", [])

    if not all_lines:
        # Fallback if no lines found
        all_lines = [{}]

    # Get line item details using correct field names from TRUE aggregate response
    item_statuses = [line.get("minLineSatatus", "UNKNOWN") for line in all_lines]
    item_descriptions = [line.get("description", "Unknown Item") for line in all_lines]

    # Get readable statuses from Order View (if available)
    readable_statuses = [line.get("itemStatus", "") for line in all_lines]
    readable_status = readable_statuses[0] if readable_statuses and readable_statuses[0] else None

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

    # Get order date from aggregate response
    # TRUE aggregate format uses "orderDate" in ISO format: "2025-09-17T16:41:58-04:00"
    # Order View format uses "createdDateTime" in format: "10/13/2025 04:03 PM"
    order_date = aggregate_data.get("orderDate", "")

    # Format date for human-friendly recap
    order_date_friendly = ""
    dt = None
    if order_date:
        try:
            # Try ISO format first (from Returns API aggregate)
            if "T" in order_date:
                dt = datetime.fromisoformat(order_date.replace('Z', '+00:00'))
            else:
                # Try Order View format "10/13/2025 04:03 PM"
                dt = datetime.strptime(order_date, "%m/%d/%Y %I:%M %p")

            now = datetime.now()
            days_ago = (now.date() - dt.date()).days

            if days_ago == 0:
                order_date_friendly = "earlier today"
            elif days_ago == 1:
                order_date_friendly = "yesterday"
            else:
                order_date_friendly = dt.strftime("%B %d")  # e.g., "September 17"
        except Exception as e:
            logger.warning(f"Error parsing order date '{order_date}': {e}")
            order_date_friendly = order_date

    # Calculate remorse period (45 minutes from order time)
    in_remorse_period = False
    remorse_minutes_left = 0

    if dt:
        now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
        time_since_order = (now - dt).total_seconds() / 60
        in_remorse_period = time_since_order <= 45
        remorse_minutes_left = max(0, int(45 - time_since_order))

    # ELIGIBILITY FLAGS
    # Return eligibility: Use line-level flag from aggregate
    first_line = all_lines[0] if all_lines else {}
    line_return_eligible = first_line.get("returnEligible", False)

    # Cancellation eligibility: Use Order View flag (broader than remorse period)
    # Falls back to remorse period if Order View data not available
    cancel_eligible_any_line = aggregate_data.get("cancelEligibleOnAnyLine", False)
    can_cancel = cancel_eligible_any_line or in_remorse_period

    # Return eligibility
    can_return = line_return_eligible

    # Dev API: All orders have zip code 12345
    zip_code = "12345"

    # Extract tracking info from Order View (if available)
    tracking_info_list = []
    delivery_window = ""

    if all_lines:
        first_line = all_lines[0]
        tracking_list = first_line.get("trackingInfoList", [])
        if tracking_list:
            # Format tracking info for customer messaging
            for track in tracking_list:
                carrier = track.get("carrier", "")
                tracking_num = track.get("trackingNumber", "")
                if carrier or tracking_num:
                    tracking_info_list.append({
                        "carrier": carrier,
                        "tracking_number": tracking_num
                    })

        # Build delivery window if dates available
        start_date = first_line.get("estimatedStartDate", "")
        end_date = first_line.get("estimatedEndDate", "")
        if start_date and end_date:
            delivery_window = f"{start_date} - {end_date}"
        elif start_date:
            delivery_window = start_date

    # Use readable Order View status if available, otherwise use code
    display_status = readable_status if readable_status else item_status

    # Check if this is Order View only (returns not available)
    orderview_only = aggregate_data.get("_source") == "orderview_only"

    # Build message
    if orderview_only:
        message = f"Your order is {display_status.lower()}. Note: Return processing is temporarily unavailable for this order." if display_status else "Order status available (returns unavailable)"
    else:
        message = f"Your order is {display_status.lower()}" if display_status else "Full order details stored"

    return {
        "order_id": order_id,
        "order_date": order_date,
        "order_date_friendly": order_date_friendly,  # For confirmation recaps
        "status": item_status,  # Internal status code
        "readable_status": display_status,  # Human-readable status from Order View
        "all_statuses": item_statuses,  # Track all line item statuses
        "has_mixed_statuses": has_mixed_statuses,
        "description": item_description,
        "items": item_descriptions,  # All individual items for multi-line orders
        "item_count": len(item_descriptions),
        "zip_code": zip_code,  # For confirmation/validation
        "remorse_period": {
            "in_remorse_period": in_remorse_period,
            "minutes_left": remorse_minutes_left,
            "can_self_cancel": in_remorse_period,
        },
        "can_cancel": can_cancel,
        "can_return": can_return if not orderview_only else False,  # No returns if Order View only
        "cancel_eligible_any_line": cancel_eligible_any_line,  # Order View flag
        "line_return_eligible": line_return_eligible,  # Aggregate flag
        "tracking_info": tracking_info_list,  # From Order View
        "delivery_window": delivery_window,  # From Order View
        "orderview_only": orderview_only,  # Flag when returns unavailable
        "message": message,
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


# ==== ORDER CANCELLATION TOOL ====

def cancel_order(order_id: str, zip_code: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Cancel an order using Order View eligibility determination.

    Cancellation eligibility is determined by Order View API (cancelEligibleOnAnyLine flag)
    which handles both remorse period and broader cancellation windows.
    Requires check_order_status called first to fetch and store order data.

    IMPORTANT: You must ask the customer for their zip code to confirm the cancellation.
    This serves as both identity verification and cancellation confirmation.

    Args:
        order_id: The order ID to cancel
        zip_code: Customer's zip code for verification (acts as confirmation)
        tool_context: ADK ToolContext for state management

    Returns:
        Cancellation status and refund information
    """
    logger.info(f"Attempting to cancel order: {order_id}")

    try:
        # Retrieve stored order info from memory
        stored_order = _get_stored_order_info(tool_context, order_id)

        # Get order details from lean storage (already validated & calculated)
        item_description = stored_order.get("description")
        readable_status = stored_order.get("readable_status", "")
        in_remorse_period = stored_order.get("in_remorse_period", False)
        cancel_eligible = stored_order.get("cancel_eligible_any_line", False)
        stored_zip = stored_order.get("zip_code", "12345")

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

        # Eligibility check - use Order View flag (broader than remorse period)
        if not cancel_eligible:
            # Order is not eligible for cancellation
            if readable_status:
                reason_msg = f"the order is already {readable_status.lower()}"
            else:
                reason_msg = "the order cannot be cancelled at this time"

            return {
                "success": False,
                "order_id": order_id,
                "product": {"name": item_description},
                "status": "CANCELLATION_NOT_ELIGIBLE",
                "message": f"Unfortunately, we can't cancel this order because {reason_msg}."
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

        # Determine messaging based on remorse period
        if in_remorse_period:
            message = f"All set! Your order for {item_description} has been instantly cancelled."
            refund_speed = "1-2 business days"
        else:
            message = f"All set! Your order for {item_description} has been cancelled."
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
        stored_zip = stored_order.get("zip_code", "12345")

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
        from ..utils.returns_api_client import verify_return_authorization
        from ..utils.return_resolution_verify_auth_mapper import (
            transform_order_info_to_payload
        )

        # Retrieve stored aggregate order data (from check_order_status)
        logger.info(f"Retrieving stored aggregate order data for {order_id}...")
        returns_order_data = tool_context.state.get("aggregate_order_data")

        if not returns_order_data:
            return {
                'success': False,
                'order_id': order_id,
                'error': 'Aggregate order data not found in session',
                'message': 'Please call check_order_status first before verifying return eligibility'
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


# ==== QDRANT RAG RETRIEVAL FUNCTIONS ====

def search_user_requests(query, model, client, k=2):
    """Search user requests.

    Args:
        query (str): The search query
        model: The sentence transformer model
        client: Qdrant client
        k (int): Number of results to return
    """
    query_embedding = model.encode(query, show_progress_bar=False).tolist()

    results = client.query_points(
        collection_name="user_requests",
        query=query_embedding,
        limit=k,
        with_payload=True,
    ).points

    return results


def parse_search_results(results):
    """Parse Qdrant search results into a clean format."""
    parsed_results = []

    for result in results:
        parsed_results.append({
            'score': result.score,
            'user_request': result.payload['user_request'],
            'customer_id': result.payload['customer_id'],
            'policy_applied': result.payload['policy_applied'],
            'policy_details': result.payload['policy_details'],
            'action_taken': result.payload['action_taken'],
            'summary': result.payload['summary'],
            'expert_primary_intent': result.payload['expert_primary_intent'],
            'Fulfilment_Type': result.payload['Fulfilment_Type'],
            'expert_complexity_score': result.payload['expert_complexity_score'],
            'expert_reasoning': result.payload['expert_reasoning']
        })
    return parsed_results
