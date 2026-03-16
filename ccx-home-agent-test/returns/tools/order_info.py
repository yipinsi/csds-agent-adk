from google.adk.tools import ToolContext
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# MOCK DATA – replace with real API calls when credentials are available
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


def _get_mock_order(order_id: str) -> Dict[str, Any]:
    """Return mock data for a known order ID, or raise for unknown IDs."""
    import copy
    if order_id not in _MOCK_ORDER_DB:
        raise ValueError(
            f"[MOCK] Order '{order_id}' not found. "
            f"Available mock order IDs: {list(_MOCK_ORDER_DB.keys())}"
        )
    return copy.deepcopy(_MOCK_ORDER_DB[order_id])


def _store_order_info(session_like, order_id: str, full_payload: Dict[str, Any]) -> None:
    # Store directly as flat top-level keys so ADK state tracking picks them up
    session_like.state["order_id"] = order_id
    session_like.state["order_info_full"] = full_payload

def _build_order_summary(full: Dict[str, Any]) -> Dict[str, Any]:
    billing = full.get("billingAddress") or {}
    order_lines = full.get("orderLines") or []
    first_vendor: Optional[str] = (order_lines[0] or {}).get("vendorName") if order_lines else None
    return {
        "customerName": full.get("customerName"),
        "customerPhone": full.get("customerPhone"),
        "billingAddress": {"addressLine1": billing.get("addressLine1"), "city": billing.get("city")},
        "firstOrderLineVendorName": first_vendor,
    }

def get_order_info(order_id: str, tool_context: ToolContext) -> Dict[str, Any]:
    """
    [MOCK] Return hardcoded order info for the given order ID and store it in
    session so downstream tools can reuse it.

    Returns a compact summary:
      - Customer name & phone
      - Billing address (line1, city)
      - First order-line vendor name
    """
    logger.info("[MOCK] get_order_info called for order_id=%s", order_id)

    full = _get_mock_order(order_id)
    _store_order_info(tool_context, order_id, full)

    summary = _build_order_summary(full)
    logger.info("[MOCK] order summary: %s", summary)
    return summary
