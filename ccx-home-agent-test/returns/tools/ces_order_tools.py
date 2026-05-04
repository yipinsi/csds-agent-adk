"""Provides functions to look up mock order information and process return resolution."""

import copy
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# ORDER INFO – mock data
# ---------------------------------------------------------------------------

def _make_order_line(
    line_number: str,
    vendor_name: str,
    sku: str,
    upc: str,
    unit_price: float,
    unit_cost: float,
    tax: float,
    fulfillment: str = "BOPIS",
    carrier: str = "UPS",
    scac: str = "UPSS",
    state_code: str = "GA",
    department: str = "30",
    cls: str = "301",
    subcls: str = "3011",
    mv_no: str = "1234567",
    model: str = "MDL-001",
) -> Dict[str, Any]:
    return {
        "orderLineNumber": line_number,
        "vendorName": vendor_name,
        "derivedFulfillmentType": fulfillment,
        "itemWeight": round(unit_cost / 20, 1),
        "enteredQty": 1,
        "safetyRecallFlag": False,
        "unitCost": unit_cost,
        "carrier": carrier,
        "scac": scac,
        "extnMVendorNo": mv_no,
        "extnDepartment": department,
        "extnClass": cls,
        "extnSubClass": subcls,
        "selectedReasonCode": "14",
        "selectedStateCode": state_code,
        "extnSkuCode": sku,
        "extnUPCCode": upc,
        "protectionPlanSku": None,
        "manufacturerName": vendor_name,
        "extnVendorStockNumber": model,
        "modelNumber": model,
        "dfcSourced": False,
        "refundInformation": {
            "unitPrice": unit_price,
            "taxAmount": tax,
            "totalRefundAmount": round(unit_price + tax, 2),
        },
        "linePriceInfo": {
            "unitPrice": unit_price,
            "extendedPrice": unit_price,
        },
        "merchandiseVendorInfo": {
            "merchandiseVendorNumber": mv_no,
            "merchandisingVendorName": vendor_name,
            "merchandiseVendorPartNumber": model,
            "currentCostAmount": unit_cost,
        },
    }


_MOCK_ORDER_DB: Dict[str, Dict[str, Any]] = {
    # ── Order 1 ── Power drill, Atlanta GA
    "WN65504942": {
        "orderId": "WN65504942",
        "customerName": "Jane Doe",
        "customerPhone": "123-345-6789",
        "billingAddress": {
            "addressLine1": "1234 Paces Ferry Rd",
            "city": "Atlanta",
            "state": "GA",
            "zipCode": "30339",
            "country": "US",
        },
        "sellerOrganizationCode": "6654",
        "orderLines": [
            _make_order_line(
                line_number="001", vendor_name="ABC Hardware Inc.",
                sku="674892", upc="012345678901",
                unit_price=99.97, unit_cost=65.00, tax=7.98,
                state_code="GA", model="ACM-99001", mv_no="1234567",
            )
        ],
    },
    # ── Order 2 ── Paint sprayer, Houston TX
    "WN72381056": {
        "orderId": "WN72381056",
        "customerName": "Robert Smith",
        "customerPhone": "123-555-0123",
        "billingAddress": {
            "addressLine1": "1234 ABC Rd",
            "city": "Houston",
            "state": "TX",
            "zipCode": "77063",
            "country": "US",
        },
        "sellerOrganizationCode": "8812",
        "orderLines": [
            _make_order_line(
                line_number="001", vendor_name="ABC Paint Solutions",
                sku="338821", upc="023456789012",
                unit_price=249.00, unit_cost=175.00, tax=20.54,
                fulfillment="SHP", carrier="FEDEX", scac="FDEG",
                state_code="TX", department="31", cls="312", subcls="3121",
                model="PPS-X200", mv_no="2345678",
            )
        ],
    },
    # ── Order 3 ── Smart thermostat, Phoenix AZ (DFC sourced)
    "WN80194733": {
        "orderId": "WN80194733",
        "customerName": "Maria Garcia",
        "customerPhone": "123-555-0456",
        "billingAddress": {
            "addressLine1": "1234 ABC Ave",
            "city": "Phoenix",
            "state": "AZ",
            "zipCode": "85012",
            "country": "US",
        },
        "sellerOrganizationCode": "3301",
        "orderLines": [
            {
                **_make_order_line(
                    line_number="001", vendor_name="SmartHome Tech",
                    sku="991034", upc="034567890123",
                    unit_price=189.00, unit_cost=120.00, tax=15.59,
                    fulfillment="SHP", carrier="UPS", scac="UPSS",
                    state_code="AZ", department="56", cls="561", subcls="5611",
                    model="SHT-T300", mv_no="3456789",
                ),
                "dfcSourced": True,
                "extnDFCSourced": "Y",
                "dfSourceFlag": "Y",
            }
        ],
    },
    # ── Order 4 ── Patio furniture set, Chicago IL (multi-line)
    "WN91047265": {
        "orderId": "WN91047265",
        "customerName": "David Johnson",
        "customerPhone": "123-555-0789",
        "billingAddress": {
            "addressLine1": "1234 ABC St",
            "city": "Chicago",
            "state": "IL",
            "zipCode": "60606",
            "country": "US",
        },
        "sellerOrganizationCode": "1127",
        "orderLines": [
            _make_order_line(
                line_number="001", vendor_name="OutdoorLiving Co",
                sku="556210", upc="045678901234",
                unit_price=549.00, unit_cost=380.00, tax=54.35,
                fulfillment="BOPIS", carrier="UPS", scac="UPSS",
                state_code="IL", department="22", cls="221", subcls="2211",
                model="OLC-PATIO6", mv_no="4567890",
            ),
            _make_order_line(
                line_number="002", vendor_name="OutdoorLiving Co",
                sku="556211", upc="045678901235",
                unit_price=129.00, unit_cost=85.00, tax=12.77,
                fulfillment="BOPIS", carrier="UPS", scac="UPSS",
                state_code="IL", department="22", cls="221", subcls="2212",
                model="OLC-CUSHION6", mv_no="4567890",
            ),
        ],
    },
}


def get_order_info(order_id: str) -> Dict[str, Any]:
    """Returns a compact summary of mock order data for the given order ID.

    Args:
        order_id: The order ID to look up (e.g., "WN65504942").

    Returns:
        A dict containing:
          - customerName: str
          - customerPhone: str
          - billingAddress: dict with addressLine1 and city
          - firstOrderLineVendorName: str or None

    Raises:
        ValueError: If the order ID is not found in the mock database.
    """
    if order_id not in _MOCK_ORDER_DB:
        raise ValueError(
            f"[MOCK] Order '{order_id}' not found. "
            f"Available mock order IDs: {list(_MOCK_ORDER_DB.keys())}"
        )

    full = copy.deepcopy(_MOCK_ORDER_DB[order_id])
    logger.info("[MOCK] get_order_info called for order_id=%s", order_id)

    billing = full.get("billingAddress") or {}
    order_lines = full.get("orderLines") or []
    first_vendor: Optional[str] = (order_lines[0] or {}).get("vendorName") if order_lines else None

    summary = {
        "customerName": full.get("customerName"),
        "customerPhone": full.get("customerPhone"),
        "billingAddress": {"addressLine1": billing.get("addressLine1"), "city": billing.get("city")},
        "firstOrderLineVendorName": first_vendor,
    }
    logger.info("[MOCK] order summary: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# RETURN RESOLUTION – mock responses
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
