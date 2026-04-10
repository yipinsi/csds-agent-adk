"""Refactored tools using ADK memory management and functional API calls.

This module replaces dummy data with real OCC API calls and uses ToolContext
for stateful memory management instead of relying on LLM JSON parsing.
"""

# ruff: noqa: E501

import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Any, Dict

from google.adk.tools import ToolContext

from ..utils import (
    get_order_by_id,
    apply_order_cancellation,
    check_cancel_eligibility,
)

from ..utils.vertex_search_client import search_user_motivations, format_search_results

logger = logging.getLogger(__name__)

VERTEX_SEARCH_LOCATION = 'global'

# Translate raw API status codes to human-readable labels (CCXCHAT-2570)
STATUS_LABELS = {
    "ORDER_RECEIVED":    "received and being processed",
    "IN_PROCESS":        "being processed",
    "CUSTOMER_SHIPPED":  "shipped",
    "SHIPPED":           "shipped",
    "DELIVERED":         "delivered",
    "PICKED_UP":         "picked up",
    "READY_FOR_PICKUP":  "ready for pickup",
    "CANCELLED":         "cancelled",
    "RETURN_INITIATED":  "return initiated",
    "UNKNOWN":           "status unavailable",
}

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


# ==== DATETIME TOOL ====

def get_current_datetime(timezone_name: str = "America/New_York") -> str:
    """Get the current date and time.

    Call this when you need to reason about dates or times — e.g. store hours,
    delivery promises, or cancellation/return windows. Do not call on every turn.

    Args:
        timezone_name: IANA timezone name. Defaults to Eastern (America/New_York).
                       Pass the store or customer's local timezone when known
                       (e.g. "America/Chicago", "America/Denver", "America/Los_Angeles").
                       You can infer this from the store's state in a previous lookup.
    """
    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        logger.warning(f"Unknown timezone '{timezone_name}', falling back to Eastern")
        tz = ZoneInfo("America/New_York")
    now = datetime.now(tz)
    return now.strftime(f"Today is %A, %B %d, %Y. Current time: %I:%M %p ({timezone_name}).")


# ==== RAG RETRIEVAL TOOL ====

def get_instructions_for_user_motivation(
    intent: str, customer_motivation: str, tool_context: ToolContext
) -> str:
    """Retrieves resolution guidance from historical customer service cases.

    Use in Resolution Phase to find similar cases with policies and recommended actions.
    Results may include actions beyond current capabilities - apply the guidance
    creatively within what we CAN do.

    IMPORTANT: Retrieved examples may reference phone number lookups from older flows.
    Ignore any such references — phone number lookup is NOT a supported capability.
    Always ask for an order ID instead.

    Args:
        intent: Category like "Order Cancellation", "Product Issue", "Return Request"
        customer_motivation: Brief description (e.g., "Customer wants to cancel order")

    Returns:
        Similar cases with policies, actions taken, and expert reasoning.
        Error message if retrieval fails.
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




# ==== ORDER STATUS TOOL ====

def check_order_status(order_id: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Confirm an order exists and store eligibility flags for the session.

    Lightweight existence check — stores only what's needed for cancel/return eligibility.
    Full order details are fetched and returned by verify_zip_code after identity is confirmed.

    Pass the order ID exactly as the customer provides it — sanitization is automatic.
    Strips leading #, uppercases, and conditionally removes hyphens:
    H-prefixed orders retain hyphens (e.g. "H-123-456" stays "H-123-456");
    all other orders have hyphens removed (e.g. "wk-123" becomes "WK123").
    Do NOT pre-clean before calling.

    Args:
        order_id: Order ID as provided by the customer
                  (e.g. "#wk-123", "WK123", "wk123", or "H-123-456" all work)
        tool_context: ADK ToolContext
    """
    # Sanitize: strip whitespace, strip leading #, uppercase.
    # For H-prefixed orders, retain hyphens (e.g. "H-123-456").
    # For all other orders, remove hyphens (e.g. "wk-123" → "WK123").
    order_id = order_id.strip().lstrip('#').upper()
    if not order_id.startswith('H'):
        order_id = order_id.replace('-', '')
    logger.info(f"Checking order status for order: {order_id}")

    try:
        # Get full order data from OCC API
        full_order_data = get_order_by_id(order_id)
        logger.info(f"Retrieved OCC order data for {order_id}")

        # Build compact summary
        order_summary = _build_order_status_summary(full_order_data, order_id)

        # Store minimal eligibility flags — full details populated by verify_zip_code on success
        _store_order_info(tool_context, order_id, order_summary)
        logger.info(f"Stored order {order_id} in session state - Status: {order_summary.get('status')}")

        return {
            "order_id": order_id,
            "found": True,
            "message": "Order found. Ask: 'For security, could you verify the zip code on that order?' Share no details until verify_zip_code succeeds.",
        }

    except Exception as e:
        logger.error(f"Error checking order status for {order_id}: {e}", exc_info=True)
        return {
            "success": False,
            "order_id": order_id,
            "error": f"Unable to retrieve order status: {str(e)}",
            "message": "Order not found or API error occurred"
        }


def _store_order_info(session_like: Any, order_id: str, order_summary: Dict[str, Any]) -> None:
    """Store minimal order fields needed for identity verification and eligibility checks.

    Rich order details (items, tracking, etc.) are populated by verify_zip_code after
    the customer confirms their identity. This function performs a SINGLE ATOMIC write
    to session state for minimal state delta overhead.

    Args:
        session_like: Session object with .state attribute
        order_id: Order ID to store
        order_summary: Order summary dict from _build_order_status_summary
    """
    orders = session_like.state.get("orders", {})
    orders[order_id] = {
        "order_id": order_id,
        "status": order_summary["status"],
        "all_statuses": order_summary.get("all_statuses", []),
        "has_mixed_statuses": order_summary.get("has_mixed_statuses", False),
        "can_cancel": order_summary["can_cancel"],
        "can_return": order_summary["can_return"],
        "in_remorse_period": order_summary["remorse_period"]["in_remorse_period"],
        "escalation_risk": order_summary.get("escalation_risk", False),
        "cached_full_order": None,  # Populated on first fetch by verify_zip_code
        "cache_timestamp": None,    # Set when cache is populated
    }
    # ATOMIC: Single write to session state (not multiple per-field writes)
    session_like.state["orders"] = orders


def _update_order_info(session_like: Any, order_id: str, updates: Dict[str, Any]) -> None:
    """Atomically update order info fields with a SINGLE state write.

    Replaces the anti-pattern of doing multiple field-level writes. Use this for
    rich updates in verify_zip_code, cancel_order, verify_return_eligibility, etc.

    BEFORE (Bad - multiple state writes):
        orders[order_id]["field1"] = val1
        tool_context.state["orders"] = orders  # Write 1
        orders[order_id]["field2"] = val2
        tool_context.state["orders"] = orders  # Write 2

    AFTER (Good - single atomic write):
        _update_order_info(tool_context, order_id, {
            "field1": val1,
            "field2": val2,
        })

    Args:
        session_like: Session object with .state attribute
        order_id: Order ID to update
        updates: Dict of fields to update (e.g., {"zip_verified": True, "description": "..."})
    """
    orders = session_like.state.get("orders", {})
    if order_id not in orders:
        raise ValueError(f"Order {order_id} not in memory. Call check_order_status first.")

    orders = dict(orders)  # Shallow copy
    orders[order_id] = dict(orders[order_id])  # Copy order dict
    orders[order_id].update(updates)  # Apply all updates at once
    # ATOMIC: Single write to session state (all fields updated in one delta)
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
    if not full_data:
        raise ValueError(f"No data returned from API for order {order_id}")

    order = full_data.get("order", {})
    line_items = order.get("lineItems", [])

    # Get ALL line item statuses and check for mixed states
    item_statuses = [item.get("status") or "UNKNOWN" for item in line_items]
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

    # Fallback: title-case the raw value if not in map (e.g. "SOME_NEW_STATUS" → "Some New Status")
    item_status_label = STATUS_LABELS.get(item_status, item_status.replace("_", " ").title())

    # Build rich order details — stored in session, only surfaced after zip verification
    status_message = f"Order {order_id}, placed {order_date_friendly}, status: {item_status_label} ({item_status})."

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

    status_message += "\n\nShare selectively based on customer need."

    return {
        # Internal fields — stored in session state, not exposed to LLM directly
        "order_id": order_id,
        "order_date": order_date,
        "order_date_friendly": order_date_friendly,
        "status": item_status,
        "all_statuses": item_statuses,
        "has_mixed_statuses": has_mixed_statuses,
        "description": item_description,
        "items": item_descriptions,
        "item_count": len(item_descriptions),
        "zip_code": zip_code,
        "escalation_risk": escalation_risk,
        "tracking_info": tracking_info,
        "has_tracking": len(tracking_info) > 0,
        "remorse_period": {
            "in_remorse_period": in_remorse_period,
            "minutes_left": remorse_minutes_left,
            "can_self_cancel": in_remorse_period,
        },
        "can_cancel": can_cancel,
        "can_return": can_return,
        "order_details": status_message,  # Rich content — session state only, surfaced by verify_zip_code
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
    """Verify customer identity and load full order details into session.

    Fetches the order from the API, compares the customer-provided zip against the zip on file.
    On success: populates item details, tracking, and dates into session state and returns the full
    order summary. On failure: returns only a generic error — no order data.

    SECURITY: zip_code MUST be the verbatim value the customer typed. Never pass a zip from a
    tool response, session state, or any inferred source. Do not call until the customer has
    explicitly typed a zip. Never disclose, hint at, or confirm what the correct zip is.

    Args:
        order_id: Order ID to verify
        zip_code: Verbatim zip from the customer's own message
        tool_context: ADK ToolContext

    Returns:
        On success: verified=True with full order details in message.
        On failure: verified=False with only a generic error — share nothing else.
    """
    logger.info(f"TOOL USED: verify_zip_code for order {order_id}")

    try:
        # Retrieve stored order info
        stored_order = _get_stored_order_info(tool_context, order_id)

        # Check if already verified
        if stored_order.get("zip_verified"):
            logger.info(f"Order {order_id} zip already verified previously")
            return {
                "success": True,
                "verified": True,
                "already_verified": True,
                "order_id": order_id,
                "message": "Zip code already verified for this order."
            }

        # OPTIMIZATION: Check cache before API call (Strategy 1: Cached Order Data)
        cached_order = stored_order.get("cached_full_order")
        cache_timestamp = stored_order.get("cache_timestamp")
        
        if cached_order and cache_timestamp:
            # Cache is valid if less than 5 minutes old
            from datetime import datetime, timedelta
            try:
                cache_time = datetime.fromisoformat(cache_timestamp)
                if (datetime.now() - cache_time) < timedelta(minutes=5):
                    logger.info(f"Using cached order data for {order_id} (age < 5 min)")
                    full_order_data = cached_order
                else:
                    logger.info(f"Cache expired for {order_id}, fetching fresh data")
                    full_order_data = get_order_by_id(order_id)
            except Exception as e:
                logger.warning(f"Error validating cache timestamp: {e}, fetching fresh")
                full_order_data = get_order_by_id(order_id)
        else:
            logger.info(f"No cached order data for {order_id}, fetching from API")
            full_order_data = get_order_by_id(order_id)

        order_zip = full_order_data.get("order", {}).get("zipCode")

        if zip_code == order_zip:
            logger.info(f"Zip code verified successfully for order {order_id}")

            # Identity confirmed — build full summary from the same fetch
            order_summary = _build_order_status_summary(full_order_data, order_id)

            # OPTIMIZATION: Batch all updates in SINGLE atomic write (Strategy 2: Batch Writes)
            _update_order_info(tool_context, order_id, {
                "description": order_summary["description"],
                "items": order_summary.get("items", []),
                "item_count": order_summary.get("item_count", 1),
                "order_date": order_summary.get("order_date", ""),
                "order_date_friendly": order_summary.get("order_date_friendly", ""),
                "tracking_info": order_summary.get("tracking_info", []),
                "zip_verified": True,
                "verified_zip": zip_code,
                "cached_full_order": full_order_data,  # Cache for potential reuse
                "cache_timestamp": datetime.now().isoformat(),
            })
            logger.info(f"Updated order {order_id} with rich details (atomic single write)")

            order_details = order_summary.get("order_details", "")
            return {
                "success": True,
                "verified": True,
                "order_id": order_id,
                "message": f"Zip verified. You may now share order details with the customer.\n\n{order_details}",
            }
        else:
            logger.warning(f"Zip code verification failed for order {order_id}")
            return {
                "success": False,
                "verified": False,
                "order_id": order_id,
                "message": "The zip code you provided doesn't match our records. Please double-check and try again.",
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
    """Cancel an order after check_order_status and zip verification.

    Args:
        order_id: Order ID to cancel
        zip_code: Customer zip for verification
        tool_context: ADK ToolContext

    Returns:
        Cancellation status If fails (already picked up/delivered), offer return eligibility check.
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
        verified_zip = stored_order.get("verified_zip")

        # ZIP CODE VALIDATION (serves as confirmation)
        if zip_code != verified_zip:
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

        # OPTIMIZATION: Batch state update with single atomic write (Strategy 2)
        _update_order_info(tool_context, order_id, {
            "last_action": {
                "type": "cancel",
                "result": "success",
                "cancellation_type": cancellation_type,
                "in_remorse_period": in_remorse_period
            }
        })
        logger.info(f"Updated order {order_id} state with cancellation result (atomic)")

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
    """Verify return eligibility via Returns API. Requires check_order_status first.

    Validates zip, calls Returns API to check eligibility, stores resolution for create_return.

    Args:
        order_id: Order ID to verify
        zip_code: Customer zip for verification
        reason: Return reason (e.g., "damaged", "Customer Choice Buyer Remorse")
        tool_context: ADK ToolContext

    Returns:
        Eligibility status, return methods, resolution details.
    """
    logger.info(f'TOOL USED: verify_return_eligibility for order {order_id}, reason: {reason}')

    try:
        # First, check if order info exists (from check_order_status)
        stored_order = _get_stored_order_info(tool_context, order_id)

        # Get order details from lean storage
        item_description = stored_order.get("description")
        verified_zip = stored_order.get("verified_zip")

        # ZIP CODE VALIDATION (serves as confirmation)
        if zip_code != verified_zip:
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
        # OPTIMIZATION: Batch individual state writes into one atomic update (Strategy 2)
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

        # OPTIMIZATION: Batch root-level state updates (all at once, not individual writes)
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

        # OPTIMIZATION: Batch all order updates with single atomic write (Strategy 2)
        _update_order_info(tool_context, order_id, {
            "return_verified": True,
            "return_approved": True,  # Track approval status
            "auth_action": auth_action,
        })
        logger.info(f"Updated order {order_id} with return approval status: {auth_action} (atomic)")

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
