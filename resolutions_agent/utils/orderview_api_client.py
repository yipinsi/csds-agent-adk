import logging
import requests
from typing import Dict, Any

from .orderview_session_oauth import get_orderview_access_token, get_orderview_cookie

logger = logging.getLogger(__name__)

# Order View API Base URL
ORDERVIEW_API_BASE = "https://home-orderview-api-q2-ext.service.homedepot.dev/orderviewapi"

# API Endpoints
ORDER_DETAILS_URL_TMPL = f"{ORDERVIEW_API_BASE}/getorderdetails/{{order_id}}?dfsMarkdowns=true"


def get_orderview_order_details(order_id: str, session) -> Dict[str, Any]:
    """
    Fetch order details from Order View API for customer-facing information.

    This endpoint provides readable order status, cancellation eligibility flags,
    tracking information, and delivery dates that enhance the customer experience.

    Args:
        order_id: The order ID to fetch details for
        session: ToolContext or session-like object for OAuth token caching

    Returns:
        Dict containing order details in Order View API format with fields:
        - orderStatus: Human-readable status (e.g., "Shipped")
        - cancelEligibleOnAnyLine: Boolean flag for cancellation eligibility
        - orderLines.*.itemStatus: Line-level status
        - orderLines.*.cancelEligible: Line-level cancellation flag
        - orderLines.*.trackingInfoList: Shipping tracking details
        - orderLines.*.estimatedStartDate/estimatedEndDate: Delivery window

    Raises:
        requests.exceptions.RequestException: If API call fails
    """
    token = get_orderview_access_token(session)
    cookie = get_orderview_cookie()
    url = ORDER_DETAILS_URL_TMPL.format(order_id=order_id)

    headers = {
        "Authorization": f"Bearer {token}",
        "Cookie": cookie,
        "Content-Type": "application/json"
    }

    logger.info(f"Fetching Order View API order details for order: {order_id}")
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()

    order_data = resp.json()
    logger.info(f"Successfully retrieved Order View API order details for {order_id}")

    return order_data
