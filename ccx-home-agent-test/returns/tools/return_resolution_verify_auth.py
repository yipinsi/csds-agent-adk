from google.adk.tools import ToolContext
import logging
from typing import Dict, Any
from returns.utils.return_resolution_verify_auth_mapper import transform_order_info_to_payload

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# MOCK RESPONSES – one scenario per order; replace with real POST call later
#
# Scenarios:
#   WN65504942 – eligible, full refund (original payment)
#   WN72381056 – NOT eligible, past 90-day return window
#   WN80194733 – eligible, store credit only (DFC-sourced item)
#   WN91047265 – partial: line 001 approved, line 002 non-returnable
# ---------------------------------------------------------------------------
_MOCK_RESPONSES: Dict[str, Dict[str, Any]] = {
    "WN65504942": {
        "returnResolutionResponseList": [
            {
                "lineNumber": "001",
                "returnResolutionCode": "REFUND",
                "returnResolutionDescription": "Full refund approved",
                "rtvIndicator": "N",
                "approvalStatus": "APPROVED",
                "refundAmount": 107.95,
                "refundMethod": "ORIGINAL_PAYMENT",
            }
        ],
        "verifyAuthResponse": {
            "authorizationStatus": "AUTHORIZED",
            "authorizationCode": "AUTH-MOCK-001",
            "transactionId": "TXN-MOCK-WN65504942",
            "approvedAmount": 107.95,
            "currencyCode": "USD",
        },
        "status": "SUCCESS",
        "ineligibilityReason": None,
    },
    "WN72381056": {
        "returnResolutionResponseList": [
            {
                "lineNumber": "001",
                "returnResolutionCode": "INELIGIBLE",
                "returnResolutionDescription": "Return window exceeded – order placed more than 90 days ago",
                "rtvIndicator": "N",
                "approvalStatus": "DENIED",
                "refundAmount": 0.0,
                "refundMethod": None,
            }
        ],
        "verifyAuthResponse": {
            "authorizationStatus": "DECLINED",
            "authorizationCode": None,
            "transactionId": "TXN-MOCK-WN72381056",
            "approvedAmount": 0.0,
            "currencyCode": "USD",
        },
        "status": "INELIGIBLE",
        "ineligibilityReason": "Return window exceeded (90 days). Order date: 2025-10-01. Current date: 2026-03-11.",
    },
    "WN80194733": {
        "returnResolutionResponseList": [
            {
                "lineNumber": "001",
                "returnResolutionCode": "STORE_CREDIT",
                "returnResolutionDescription": "Return approved – store credit issued (DFC-sourced item)",
                "rtvIndicator": "Y",
                "approvalStatus": "APPROVED",
                "refundAmount": 204.59,
                "refundMethod": "STORE_CREDIT",
            }
        ],
        "verifyAuthResponse": {
            "authorizationStatus": "AUTHORIZED",
            "authorizationCode": "AUTH-MOCK-003",
            "transactionId": "TXN-MOCK-WN80194733",
            "approvedAmount": 204.59,
            "currencyCode": "USD",
        },
        "status": "SUCCESS",
        "ineligibilityReason": None,
    },
    "WN91047265": {
        "returnResolutionResponseList": [
            {
                "lineNumber": "001",
                "returnResolutionCode": "REFUND",
                "returnResolutionDescription": "Full refund approved",
                "rtvIndicator": "N",
                "approvalStatus": "APPROVED",
                "refundAmount": 603.35,
                "refundMethod": "ORIGINAL_PAYMENT",
            },
            {
                "lineNumber": "002",
                "returnResolutionCode": "INELIGIBLE",
                "returnResolutionDescription": "Non-returnable item – clearance/final sale",
                "rtvIndicator": "N",
                "approvalStatus": "DENIED",
                "refundAmount": 0.0,
                "refundMethod": None,
            },
        ],
        "verifyAuthResponse": {
            "authorizationStatus": "AUTHORIZED",
            "authorizationCode": "AUTH-MOCK-004",
            "transactionId": "TXN-MOCK-WN91047265",
            "approvedAmount": 603.35,
            "currencyCode": "USD",
        },
        "status": "PARTIAL",
        "ineligibilityReason": "Line 002 (OLC-CUSHION6) is a final-sale item and cannot be returned.",
    },
}

def _get_stored_order_info(session_like) -> Dict[str, Any]:
    """Retrieve the full order info stored by the order_info tool."""
    order_info = session_like.state.get("order_info_full")
    if not order_info:
        raise ValueError("No order information found in session. Please call get_order_info first.")
    return order_info

def _store_resolution_response(session_like, response_data: Dict[str, Any]) -> None:
    """Store the return resolution response in session."""
    session_like.state["return_resolution_response"] = response_data


def get_return_resolution_verify_auth(return_reason: str, tool_context: ToolContext) -> Dict[str, Any]:
    """
    [MOCK] Process return resolution and verify auth using stored order information.
    Requires order_info to be called first to populate session data.

    Args:
        return_reason: The customer's reason for returning, collected before this call.

    Returns:
        Dict containing return resolution and authorization verification results.
        status can be: SUCCESS | INELIGIBLE | PARTIAL
    """
    import copy

    stored_order_info = _get_stored_order_info(tool_context)
    order_id = stored_order_info.get("orderId", "")

    # Store the return reason so create_return can reference it
    tool_context.state["return_reason"] = return_reason

    # Build (but don't send) the payload – useful for local debugging
    payload = transform_order_info_to_payload(stored_order_info)
    logger.info("[MOCK] Would POST to return-resolution-verify-auth with orderIds=%s", payload.get("orderIds"))

    if order_id not in _MOCK_RESPONSES:
        raise ValueError(
            f"[MOCK] No return scenario defined for order '{order_id}'. "
            f"Available: {list(_MOCK_RESPONSES.keys())}"
        )

    response_data = copy.deepcopy(_MOCK_RESPONSES[order_id])
    response_data["orderId"] = order_id

    _store_resolution_response(tool_context, response_data)
    logger.info("[MOCK] return resolution response stored – status=%s", response_data.get("status"))
    return response_data