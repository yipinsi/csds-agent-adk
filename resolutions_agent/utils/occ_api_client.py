from typing import Any, Dict
import os
import requests

# API Configuration
BASE_URL = os.environ.get("OCC_BASE_URL")
STATIC_AUTH_GUID = os.environ.get("OCC_STATIC_AUTH_GUID")
SESSION_ID = os.environ.get("OCC_SESSION_ID")

def headers_config() -> Dict[str, str]:
    if not STATIC_AUTH_GUID or not SESSION_ID:
        raise ValueError("OCC_STATIC_AUTH_GUID and OCC_SESSION_ID environment variables must be set")
    return {
        "staticAuthGuid": STATIC_AUTH_GUID,
        "sessionId": SESSION_ID,
    }


def search_orders_by_phone(phone_number: str, limit: int = 4) -> Dict[str, Any]:
    """Search for orders associated with a phone number.

    Args:
        phone_number: Customer phone number
        limit: Maximum number of orders to return (default: 4)

    Returns:
        Dict containing order search results

    Raises:
        requests.HTTPError: If API request fails
    """
    url = f"{BASE_URL}/api/orders/by-phone/{phone_number}"
    resp = requests.get(url, headers=headers_config(), params={"limit": limit}, timeout=15)
    resp.raise_for_status()
    return resp.json()


def get_order_by_id(order_id: str) -> Dict[str, Any]:
    """Get detailed order information by order ID.

    Args:
        order_id: The order ID to retrieve

    Returns:
        Dict containing full order details including line items, tracking, etc.

    Raises:
        requests.HTTPError: If API request fails
    """
    url = f"{BASE_URL}/api/orders/{order_id}"
    resp = requests.get(url, headers=headers_config(), timeout=15)
    resp.raise_for_status()
    return resp.json()


def check_cancel_eligibility(order_number: str) -> bool:
    """Check if an order is eligible for cancellation.

    Args:
        order_number: The order number to check

    Returns:
        bool: True if order can be cancelled, False otherwise

    Raises:
        requests.HTTPError: If API request fails
    """
    url = f"{BASE_URL}/api/orders/{order_number}/cancel/eligibility"
    resp = requests.get(url, headers=headers_config(), timeout=15)
    resp.raise_for_status()
    return resp.json()


def apply_order_cancellation(order_number: str) -> str:
    """Apply cancellation to an order.

    Args:
        order_number: The order number to cancel

    Returns:
        str: Cancellation status response (e.g., "AUTO", "MANUAL")

    Raises:
        requests.HTTPError: If API request fails
    """
    url = f"{BASE_URL}/api/orders/{order_number}/cancel/apply"
    resp = requests.post(url, headers=headers_config(), timeout=15)
    resp.raise_for_status()
    return resp.text.strip('"')
