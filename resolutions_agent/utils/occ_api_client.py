"""OCC API client for order operations.

This module provides functions to interact with the OCC (Order Management) API
for retrieving order information and applying cancellations.
"""

import os
from typing import Any, Dict

import requests

# API Configuration
BASE_URL = os.environ.get(
    "OCC_BASE_URL",
    "https://thdivr-order-webhook-in.np-contactctrapps-dev.gcp.homedepot.com"
)
STATIC_AUTH_GUID = os.environ.get(
    "OCC_STATIC_AUTH_GUID",
    "d7294e81-4ae1-4099-907c-a8ea4707ff9c"
)
SESSION_ID = os.environ.get(
    "OCC_SESSION_ID",
    "f69b1e-e00-f1d-b4a-7c8204cf9"
)

DEFAULT_HEADERS = {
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
    resp = requests.get(url, headers=DEFAULT_HEADERS, params={"limit": limit}, timeout=15)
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
    resp = requests.get(url, headers=DEFAULT_HEADERS, timeout=15)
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
    resp = requests.post(url, headers=DEFAULT_HEADERS, timeout=15)
    resp.raise_for_status()
    return resp.text.strip('"')  # API returns quoted string like "AUTO"
