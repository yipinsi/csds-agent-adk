"""Provides a function to process return resolution and verify authorization for a given order."""

import logging
from typing import Dict, Any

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

def get_return_resolution_verify_auth(order_info: Dict[str, Any], return_reason: str) -> Dict[str, Any]:
    """Processes mock return resolution and verifies authorization for the given order.

    Args:
        order_info: The full order info dict returned by get_order_info (e.g., the dict
            for order "WN65504942").
        return_reason: The customer's reason for returning the item.

    Returns:
        A dict containing return resolution and authorization verification results.
        The "status" key will be one of: ``SUCCESS``, ``INELIGIBLE``, or ``PARTIAL``.

    Raises:
        ValueError: If no mock return scenario is defined for the given order ID.
    """
    import copy

    order_id = order_info.get("orderId", "")

    if order_id not in _MOCK_RESPONSES:
        raise ValueError(
            f"[MOCK] No return scenario defined for order '{order_id}'. "
            f"Available: {list(_MOCK_RESPONSES.keys())}"
        )

    response_data = copy.deepcopy(_MOCK_RESPONSES[order_id])
    response_data["orderId"] = order_id
    response_data["returnReason"] = return_reason

    logger.info("[MOCK] return resolution response – status=%s", response_data.get("status"))
    return response_data