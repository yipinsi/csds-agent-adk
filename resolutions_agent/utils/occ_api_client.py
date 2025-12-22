from typing import Any, Dict
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
import requests


class OCCSettings(BaseSettings):    
    model_config = SettingsConfigDict(env_prefix='occ_', env_file_encoding="utf-8")

    BASE_URL: str
    STATIC_AUTH_GUID: str
    SESSION_ID: str 

config = OCCSettings() # type: ignore
print(config)

def headers_config(config: OCCSettings) -> Dict[str, str]:
    return {
        "staticAuthGuid": config.STATIC_AUTH_GUID,
        "sessionId": config.SESSION_ID,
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
    url = f"{config.BASE_URL}/api/orders/by-phone/{phone_number}"
    resp = requests.get(url, headers=headers_config(config), params={"limit": limit}, timeout=15)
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
    url = f"{config.BASE_URL}/api/orders/{order_id}"
    resp = requests.get(url, headers=headers_config(config), timeout=15)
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
    url = f"{config.BASE_URL}/api/orders/{order_number}/cancel/eligibility"
    resp = requests.get(url, headers=headers_config(config), timeout=15)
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
    url = f"{config.BASE_URL}/api/orders/{order_number}/cancel/apply"
    resp = requests.post(url, headers=headers_config(config), timeout=15)
    resp.raise_for_status()
    return resp.text.strip('"')
