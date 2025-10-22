from typing import Dict, Any, List


def transform_order_info_to_payload(order_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Transform order info from Returns API into the payload format
    required for return resolution and verify auth requests.

    Args:
        order_info: Full order details from Returns API /aggeregate-orderdetails

    Returns:
        Payload dict for /return-resolution-verify-auth endpoint
    """
    line = order_info.get("orderLines", [{}])[0]
    refund_info = line.get("refundInformation", {}) or {}
    line_price_info = line.get("linePriceInfo", {}) or {}
    vendor_info = line.get("merchandiseVendorInfo", {}) or {}

    # Extract vendor information with fallbacks
    merch_unit_cost = vendor_info.get("currentCostAmount", refund_info.get("unitPrice", 0))
    item_cost = vendor_info.get("currentCostAmount", line.get("unitCost", 0))
    mvendor_name = vendor_info.get("merchandisingVendorName", line.get("manufacturerName"))
    mvendor_part_nbr = vendor_info.get("merchandiseVendorPartNumber",
                                       line.get("extnVendorStockNumber", line.get("modelNumber")))
    dfc_sourced = line.get("dfcSourced", False)

    # Build return resolution request
    return_resolution = _build_return_resolution(line, vendor_info, order_info,
                                                 merch_unit_cost, item_cost,
                                                 mvendor_name, mvendor_part_nbr, dfc_sourced)

    # Build verify auth request
    verify_auth = _build_verify_auth(order_info, line, refund_info, line_price_info)

    return {
        "returnResolutionRequestList": [return_resolution],
        "verifyAuthRequest": verify_auth,
        "orderIds": [order_info.get("orderId")],
        "agentId": "System",
        "applicationName": "HOME"
    }


def _build_return_resolution(line: Dict[str, Any], vendor_info: Dict[str, Any],
                             order_info: Dict[str, Any], merch_unit_cost: float,
                             item_cost: float, mvendor_name: str,
                             mvendor_part_nbr: str, dfc_sourced: bool) -> Dict[str, Any]:
    """Build the return resolution request portion."""
    return_resolution = {
        "lineNumber": line.get("orderLineNumber"),
        "derivedFulfillmentType": line.get("derivedFulfillmentType"),
        "itemWeight": line.get("itemWeight"),
        "returnQuantity": line.get("enteredQty", 1),
        "safetyRecallFlag": line.get("safetyRecallFlag"),
        "merchUnitCost": merch_unit_cost,
        "unitCost": line.get("unitCost"),
        "carrier": line.get("carrier"),
        "scac": line.get("scac"),
        "merchandiseVendorNumber": vendor_info.get("merchandiseVendorNumber", line.get("extnMVendorNo")),
        "departmentNumber": line.get("extnDepartment"),
        "classNumber": line.get("extnClass"),
        "subclassNumber": line.get("extnSubClass"),
        "rtvReasonCode": line.get("selectedReasonCode", "14"),
        "stateCode": line.get("selectedStateCode", ""),
        "countryCode": "US",
        "merchandiseTypeCode": "S",
        "itemCost": item_cost,
        "storeNumber": order_info.get("sellerOrganizationCode"),
        "rlcEligibleFlag": "N",
        "skuNumber": line.get("extnSkuCode"),
        "upc": line.get("extnUPCCode"),
        "systemId": "5",
        "isOnlineItem": "Y",
        "protectionPlanSku": line.get("protectionPlanSku"),
        "mvendorName": mvendor_name,
        "mvendorPartNbr": mvendor_part_nbr
    }

    if dfc_sourced:
        return_resolution["extnDFCSourced"] = "Y"
        return_resolution["dfSourceFlag"] = "Y"

    return return_resolution


def _build_verify_auth(order_info: Dict[str, Any], line: Dict[str, Any],
                       refund_info: Dict[str, Any], line_price_info: Dict[str, Any]) -> Dict[str, Any]:
    """Build the verify auth request portion."""
    ordered_qty = line.get("orderedQty", 1)
    sales_tax = (line_price_info.get("salesTax", 0) / ordered_qty) if ordered_qty > 0 else 0
    shipping_cost = (line_price_info.get("shippingCost", 0) / ordered_qty) if ordered_qty > 0 else 0
    shipping_tax = (line_price_info.get("shippingTax", 0) / ordered_qty) if ordered_qty > 0 else 0

    return {
        "agentId": "CDA11",
        "requestType": "AUTH",
        "orderId": order_info.get("orderId"),
        "orderDate": order_info.get("orderDate"),
        "customerId": order_info.get("customerId"),
        "paymentMethods": order_info.get("paymentMethods", []),
        "chargeTransactionDetails": order_info.get("chargeTransactionDetails", []),
        "orderLines": [{
            "lineNumber": line.get("orderLineNumber"),
            "returnQty": line.get("enteredQty", 1),
            "extnSkuCode": line.get("extnSkuCode"),
            "unitPrice": refund_info.get("unitPrice", line_price_info.get("unitPrice", 0)),
            "listPrice": line_price_info.get("unitPrice", 0),
            "salesTax": sales_tax,
            "shippingCost": shipping_cost,
            "shippingTax": shipping_tax,
            "originalShippingCost": line_price_info.get("originalShippingCost", 0),
            "safetyRecallFlag": line.get("safetyRecallFlag"),
            "returnReasonDesc": line.get("reasonDescription", "Customer Choice Buyer Remorse"),
            "shippingAddress": line.get("shippingAddress", {})
        }]
    }
