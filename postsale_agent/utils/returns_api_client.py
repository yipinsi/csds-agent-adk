import logging
import requests
import os
from typing import Dict, Any

from .returns_session_oauth import get_returns_access_token, get_returns_cookie

logger = logging.getLogger(__name__)

# Returns API Base URL
RETURNS_API_BASE = os.getenv("RETURNS_API_BASE", "https://home-returns-api-q2-ext.service.homedepot.dev/returnsapi/returns")

# API Endpoints
ORDER_INFO_URL_TMPL = f"{RETURNS_API_BASE}/aggeregate-orderdetails/{{order_id}}"
RETURN_RESOLUTION_URL = f"{RETURNS_API_BASE}/return-resolution-verify-auth"
CREATE_RETURN_URL = f"{RETURNS_API_BASE}/create-return"


def get_returns_order_details(order_id: str, session) -> Dict[str, Any]:
    """
    Fetch aggregated order details from Returns API for return processing.

    This endpoint provides order information specifically formatted for returns processing,
    which is different from the OCC API order format.

    Args:
        order_id: The order ID to fetch details for
        session: ToolContext or session-like object for OAuth token caching

    Returns:
        Dict containing full order details in Returns API format

    Raises:
        requests.exceptions.RequestException: If API call fails
    """
    token = get_returns_access_token(session)
    cookie = get_returns_cookie()
    url = ORDER_INFO_URL_TMPL.format(order_id=order_id)

    headers = {
        "Authorization": f"Bearer {token}",
        "Cookie": cookie,
        "Content-Type": "application/json"
    }

    logger.info(f"Fetching Returns API order details for order: {order_id}")
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()

    order_data = resp.json()
    logger.info(f"Successfully retrieved Returns API order details for {order_id}")

    return order_data


def verify_return_authorization(payload: Dict[str, Any], session) -> Dict[str, Any]:
    """
    Verify return authorization and get return resolution details from Returns API.

    This endpoint validates the return eligibility, determines return methods,
    and provides authorization for the return.

    Args:
        payload: Request payload for return resolution verify auth
        session: ToolContext or session-like object for OAuth token caching

    Returns:
        Dict containing return resolution and authorization verification results

    Raises:
        requests.exceptions.RequestException: If API call fails
    """
    token = get_returns_access_token(session)
    cookie = get_returns_cookie()

    headers = {
        "Authorization": f"Bearer {token}",
        "Cookie": cookie,
        "Content-Type": "application/json"
    }

    logger.info("Calling return resolution verify auth API")
    logger.debug(f"Request payload: {payload}")

    resp = requests.post(RETURN_RESOLUTION_URL, json=payload, headers=headers, timeout=60)
    resp.raise_for_status()

    response_data = resp.json()
    logger.info("Return resolution verify auth completed successfully")

    return response_data


def create_return_request(payload: Dict[str, Any], session) -> Dict[str, Any]:
    """
    Create a return request via Returns API.

    This endpoint creates the actual return, generates tracking numbers,
    and initiates the return process.

    Args:
        payload: Request payload for create return
        session: ToolContext or session-like object for OAuth token caching

    Returns:
        Dict containing create return response with tracking and return details

    Raises:
        requests.exceptions.RequestException: If API call fails
        RuntimeError: If API returns error status
    """
    token = get_returns_access_token(session)
    cookie = get_returns_cookie()

    headers = {
        "Authorization": f"Bearer {token}",
        "Cookie": cookie,
        "Content-Type": "application/json"
    }

    logger.info("Creating return via Returns API")
    logger.debug(f"Request payload: {payload}")

    resp = requests.post(CREATE_RETURN_URL, json=payload, headers=headers, timeout=30)

    # Log response details for debugging
    logger.info(f"Response status: {resp.status_code}")

    if resp.status_code != 200:
        # Log the error response body
        try:
            error_body = resp.json()
            logger.error(f"API Error Response: {error_body}")
        except:
            logger.error(f"API Error Response (raw): {resp.text}")

        resp.raise_for_status()

    response_data = resp.json()
    logger.info("Create return request completed successfully")

    return response_data
