# returns/tools/create_return.py
from google.adk.tools import ToolContext
import logging, json
from typing import Dict, Any
from returns.utils.create_return_mapper import transform_to_create_return_payload

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# MOCK RESPONSE – replace with real POST call when credentials are available
# ---------------------------------------------------------------------------
_MOCK_CREATE_RETURN_RESPONSE: Dict[str, Any] = {
    "returnId": "RTN-MOCK-20260309-001",
    "returnStatus": "CREATED",
    "trackingNumber": "1Z999MOCK0000000000",
    "carrier": "UPS",
    "returnLabel": "https://mock-label.homedepot.dev/RTN-MOCK-20260309-001.pdf",
    "estimatedRefundAmount": 107.95,
    "refundMethod": "ORIGINAL_PAYMENT",
    "refundTimelineDays": 5,
    "returnLines": [
        {
            "lineNumber": "001",
            "skuNumber": "674892",
            "returnQuantity": 1,
            "lineStatus": "ACCEPTED",
        }
    ],
    "status": "SUCCESS",
}

def _get_stored_order_info(session_like) -> Dict[str, Any]:
    """Retrieve the full order info stored by the order_info tool."""
    return session_like.state.get("order_info_full")

def _get_stored_verify_auth_response(session_like) -> Dict[str, Any]:
    """Retrieve the verify auth response stored by the return_resolution_verify_auth tool."""
    return session_like.state.get("return_resolution_response")

def _store_create_return_response(session_like, response_data: Dict[str, Any]) -> None:
    """Store the create return response in session."""
    session_like.state["create_return_response"] = response_data

def create_return(num_boxes: int, refund_type: str, tool_context: ToolContext) -> Dict[str, Any]:
    """
    [MOCK] Create a return using stored order information and verify auth response.
    Requires both order_info and return_resolution_verify_auth to be called first.

    Args:
        num_boxes: Number of boxes the customer needs for the return shipment.
        refund_type: Customer's chosen refund method ('ORIGINAL_PAYMENT' or 'STORE_CREDIT').

    Respects the resolution status:
      - INELIGIBLE  → returns a not-created response with the ineligibility reason
      - SUCCESS      → creates return for all approved lines
      - PARTIAL      → creates return only for APPROVED lines, skips DENIED lines
    """
    import copy

    stored_order_info = _get_stored_order_info(tool_context)
    if not stored_order_info:
        return {"error": "Order information not found. Please call get_order_info_tool first.", "returnStatus": "FAILED"}

    stored_verify_auth_response = _get_stored_verify_auth_response(tool_context)
    if not stored_verify_auth_response:
        return {"error": "Return eligibility not checked yet. Please call get_return_resolution_verify_auth_tool first.", "returnStatus": "FAILED"}

    # Store customer inputs in session for reference
    tool_context.state["num_boxes"] = num_boxes
    tool_context.state["refund_type"] = refund_type

    order_id = stored_order_info.get("orderId", "UNKNOWN")
    resolution_status = stored_verify_auth_response.get("status", "SUCCESS")
    auth_status = stored_verify_auth_response.get("verifyAuthResponse", {}).get("authorizationStatus")

    # ── Fully ineligible: do not create a return ─────────────────────────────
    if resolution_status == "INELIGIBLE" or auth_status == "DECLINED":
        reason = stored_verify_auth_response.get("ineligibilityReason", "Order is not eligible for return.")
        logger.info("[MOCK] Return not created for order %s – INELIGIBLE: %s", order_id, reason)
        response_data = {
            "returnId": None,
            "returnStatus": "NOT_CREATED",
            "orderId": order_id,
            "status": "INELIGIBLE",
            "ineligibilityReason": reason,
        }
        _store_create_return_response(tool_context, response_data)
        return response_data

    # ── Build (but don't send) the payload for debugging ─────────────────────
    payload = transform_to_create_return_payload(stored_order_info, stored_verify_auth_response)
    logger.info("[MOCK] Would POST to create-return for orderId=%s", payload.get("orderId"))
    logger.info("[MOCK] payload: %s", json.dumps(payload, indent=2, default=str))

    # ── Build return lines – only include APPROVED lines ─────────────────────
    resolution_list = stored_verify_auth_response.get("returnResolutionResponseList", [])
    approved_lines = [
        {
            "lineNumber": line["lineNumber"],
            "skuNumber": next(
                (ol.get("extnSkuCode") for ol in stored_order_info.get("orderLines", [])
                 if ol.get("orderLineNumber") == line["lineNumber"]),
                "N/A",
            ),
            "returnQuantity": 1,
            "lineStatus": "ACCEPTED",
            "refundMethod": line.get("refundMethod"),
            "refundAmount": line.get("refundAmount"),
        }
        for line in resolution_list
        if line.get("approvalStatus") == "APPROVED"
    ]
    denied_lines = [
        {
            "lineNumber": line["lineNumber"],
            "lineStatus": "REJECTED",
            "reason": line.get("returnResolutionDescription"),
        }
        for line in resolution_list
        if line.get("approvalStatus") == "DENIED"
    ]

    total_refund = stored_verify_auth_response.get("verifyAuthResponse", {}).get("approvedAmount", 0.0)
    # Use the customer's chosen refund type; fall back to the resolution's suggestion
    effective_refund_method = refund_type if refund_type in ("ORIGINAL_PAYMENT", "STORE_CREDIT") \
        else (approved_lines[0].get("refundMethod") if approved_lines else "ORIGINAL_PAYMENT")

    response_data = copy.deepcopy(_MOCK_CREATE_RETURN_RESPONSE)
    response_data.update({
        "returnId": f"RTN-MOCK-{order_id}-001",
        "returnStatus": "CREATED",
        "orderId": order_id,
        "status": resolution_status,          # SUCCESS or PARTIAL
        "estimatedRefundAmount": total_refund,
        "refundMethod": effective_refund_method,
        "numBoxes": num_boxes,
        "returnLines": approved_lines,
        "deniedLines": denied_lines,
        "ineligibilityReason": stored_verify_auth_response.get("ineligibilityReason"),
    })

    _store_create_return_response(tool_context, response_data)
    logger.info("[MOCK] create return response stored – status=%s, approved_lines=%d, denied_lines=%d",
                resolution_status, len(approved_lines), len(denied_lines))
    return response_data