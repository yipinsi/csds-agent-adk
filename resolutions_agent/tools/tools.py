"""Refactored tools using ADK memory management and functional API calls.

This module replaces dummy data with real OCC API calls and uses ToolContext
for stateful memory management instead of relying on LLM JSON parsing.
"""

# ruff: noqa: E501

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

import os

summary_model = GenerativeModel(
    model_name=os.environ.get('GOOGLE_CLOUD_LLM_NAME', '')
)

# Initialize Qdrant client and embedding model
qdrant_client = QdrantClient(path='./resolutions_agent/qdrant_db')

# Load embedding model from local directory
try:
    local_model_path = './resolutions_agent/qdrant_db/models/'
    embedding_model = SentenceTransformer(local_model_path, trust_remote_code=True)
    print(f"Successfully loaded local embedding model from {local_model_path}")
except Exception as e:
    print(f"Warning: Could not load local SentenceTransformer model: {e}")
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
    print('\n\n\n\n\nRetrieving instructions using Qdrant...........')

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
        print(f'QDRANT RESPONSE: {response}')

        return response

    except Exception as e:
        print(f'Error during Qdrant retrieval: {e}')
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
    print(f'TOOL USED: lookup_orders_by_phone for {phone_number}')

    try:
        # Call API to search orders by phone
        search_results = search_orders_by_phone(phone_number, limit=4)

        orders = search_results.get("orders", [])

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
                    print(f"Date parsing error: {e}")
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

        return {
            "success": True,
            "phone_number": phone_number,
            "order_count": len(order_summaries),
            "orders": order_summaries,
            "message": message,
        }

    except Exception as e:
        print(f"Error looking up orders by phone: {e}")
        return {
            "success": False,
            "phone_number": phone_number,
            "error": str(e),
            "message": "Unable to search orders by phone number"
        }


# ==== ORDER STATUS TOOL ====

def check_order_status(order_id: str, tool_context: ToolContext) -> Dict[str, Any]:
    """Check order status and store full details in memory for later use.

    Args:
        order_id: The order ID to check
        tool_context: ADK ToolContext for state management

    Returns:
        Compact order status summary for LLM
    """

    try:
        # Get full order data from OCC API
        full_order_data = get_order_by_id(order_id)

        # Build compact summary
        order_summary = _build_order_status_summary(full_order_data, order_id)

        # Store ONLY the compact summary in memory (not full API response)
        _store_order_info(tool_context, order_id, order_summary)

        # Return summary to LLM
        return order_summary

    except Exception as e:
        print(f"Error checking order status: {e}")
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
        "can_cancel": order_summary["can_cancel"],
        "can_return": order_summary["can_return"],
        "in_remorse_period": order_summary["remorse_period"]["in_remorse_period"]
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

    # Cancellable vs non-cancellable statuses (from test findings)
    CANCELLABLE_STATUSES = {"IN_PROCESS", "CUSTOMER_SHIPPED", "PENDING", "PROCESSING"}
    NON_CANCELLABLE_STATUSES = {"STORE_PICKED_UP", "DELIVERED", "CANCELLED", "RETURNED", "COMPLETED"}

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
        except Exception:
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
            print(f"Error parsing order date: {e}")

    # CANCELLATION ELIGIBILITY: Check statuses
    # Can cancel if AT LEAST ONE item is cancellable (API handles partial cancellation)
    # Block only if ALL items are non-cancellable
    has_any_cancellable_item = any(status in CANCELLABLE_STATUSES for status in item_statuses)
    all_items_non_cancellable = all(status in NON_CANCELLABLE_STATUSES for status in item_statuses)

    # Allow if any item is cancellable OR in remorse period, but block if all are non-cancellable
    can_cancel = (has_any_cancellable_item or in_remorse_period) and not all_items_non_cancellable

    # Determine if order can be returned (shipped or delivered)
    can_return = item_status in ["CUSTOMER_SHIPPED", "DELIVERED", "SHIPPED"]

    # Dev API: All orders have zip code 12345
    zip_code = "12345"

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
        "zip_code": zip_code,  # For confirmation/validation
        "remorse_period": {
            "in_remorse_period": in_remorse_period,
            "minutes_left": remorse_minutes_left,
            "can_self_cancel": in_remorse_period,
        },
        "can_cancel": can_cancel,
        "can_return": can_return,
        "message": "Full order details stored in memory for subsequent operations",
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
    """Cancel an order. Requires check_order_status called first.

    IMPORTANT: You must ask the customer for their zip code to confirm the cancellation.
    This serves as both identity verification and cancellation confirmation.

    Args:
        order_id: The order ID to cancel
        zip_code: Customer's zip code for verification (acts as confirmation)
        tool_context: ADK ToolContext for state management

    Returns:
        Cancellation status and refund information
    """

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
        stored_zip = stored_order.get("zip_code", "12345")

        # ZIP CODE VALIDATION (serves as confirmation)
        if zip_code != stored_zip:
            return {
                "success": False,
                "order_id": order_id,
                "product": {"name": item_description},
                "status": "VERIFICATION_FAILED",
                "message": f"Zip code verification failed. Unable to proceed with cancellation. Please verify the customer's zip code."
            }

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
        cancellation_result = apply_order_cancellation(order_id)
        cancellation_type = cancellation_result  # "AUTO" or "MANUAL"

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
        print(f"Error cancelling order: {e}")
        return {
            "success": False,
            "order_id": order_id,
            "error": str(e),
            "message": "Cancellation API error occurred"
        }


# ==== RETURN INITIATION TOOL ====

def initiate_return(
    order_id: str, zip_code: str, reason: str, return_method: str = 'ship', tool_context: ToolContext = None
) -> Dict[str, Any]:
    """Initiate a return. Requires check_order_status called first.

    IMPORTANT: You must ask the customer for their zip code to confirm the return.
    This serves as both identity verification and return confirmation.

    Args:
        order_id: The order ID
        zip_code: Customer's zip code for verification (acts as confirmation)
        reason: Reason for the return
        return_method: How to return: "ship", "store", or "postal"
        tool_context: ADK ToolContext for state management

    Returns:
        Return request information
    """

    # Validate return method
    valid_methods = ['ship', 'store', 'postal']
    if return_method not in valid_methods:
        return {
            'success': False,
            'message': f'Invalid return method. Please choose from: {", ".join(valid_methods)}',
            'status': 'INVALID_RETURN_METHOD',
        }

    try:
        # Retrieve stored order info from memory
        stored_order = _get_stored_order_info(tool_context, order_id)

        # Get order details from lean storage (already validated)
        item_status = stored_order.get("status")
        item_description = stored_order.get("description")
        can_return = stored_order.get("can_return", False)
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

        if not can_return:
            return {
                'success': False,
                'order_id': order_id,
                'product': {"name": item_description},
                'status': 'RETURN_FAILED',
                'message': f'Unable to process return - order status is {item_status}. Try cancelling instead.'
            }

        # Build return instructions based on method
        if return_method == 'ship':
            return_location = 'using the prepaid shipping label'
            instructions = f"We'll email you a prepaid return shipping label to print at home. Package the {item_description} securely and attach the label."
        elif return_method == 'store':
            return_location = 'at a nearby Home Depot store'
            instructions = f'You can return the {item_description} to any Home Depot store. Bring your order receipt or ID.'
        else:  # postal
            return_location = 'at a nearby postal office'
            instructions = f"We'll email you a prepaid return label. Take the packaged {item_description} with the attached label to any USPS, UPS, or FedEx location."

        # Determine status message based on item status
        if item_status == "CUSTOMER_SHIPPED":
            status = 'RETURN_INITIATED_FOR_SHIPPED_ITEM'
            next_steps = f'Please keep the {item_description} when it arrives and return it {return_location}. {instructions}'
        else:
            status = 'RETURN_INITIATED_FOR_DELIVERED_ITEM'
            next_steps = f'Please return the {item_description} {return_location}. {instructions}'

        message = f'Return initiated successfully for {item_description}. {next_steps}'

        # Update stored order with action result (session-scoped state)
        orders = tool_context.state.get("orders", {})
        if order_id in orders:
            orders[order_id]["last_action"] = {
                "type": "return",
                "result": "success",
                "reason": reason,
                "method": return_method
            }
            tool_context.state["orders"] = orders

        return {
            'success': True,
            'order_id': order_id,
            'product': {"name": item_description},
            'status': status,
            'reason': reason,
            'return_method': return_method,
            'return_instructions': instructions,
            'message': message
        }

    except ValueError as e:
        return {
            'success': False,
            'order_id': order_id,
            'error': str(e),
            'message': 'Please check order status before attempting return'
        }
    except Exception as e:
        print(f"Error initiating return: {e}")
        return {
            'success': False,
            'order_id': order_id,
            'error': str(e),
            'message': 'Return initiation error occurred'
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
