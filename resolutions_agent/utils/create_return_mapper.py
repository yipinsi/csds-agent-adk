from typing import Dict, Any


def transform_to_create_return_payload(order_info: Dict[str, Any],
                                       verify_auth_response: Dict[str, Any]) -> Dict[str, Any]:
    """
    Transform order info and verify auth response into the payload format
    required for create return request based on the API schema.

    Args:
        order_info: The stored order information from Returns API /aggeregate-orderdetails
        verify_auth_response: The stored response from return_resolution_verify_auth

    Returns:
        Dict containing the create return payload matching the API schema
    """
    line = order_info.get("orderLines", [{}])[0]

    # Extract verify auth data
    verify_auth_data = verify_auth_response.get("verifyAuthResponse", {})

    # Build the create return payload according to the example
    return {
        "orderId": order_info.get("orderId"),
        "orderVersionId": order_info.get("extnOrderVersionId"),
        "sellerOrganizationCode": order_info.get("sellerOrganizationCode"),
        "systemRefence": "CDA",  # Note: keeping the typo from API
        "agentId": "CDA11",
        "googleExpressOrder": "N",
        "shipNode": order_info.get("sellerOrganizationCode"),
        "notes": "Return processed via CSDS Resolutions Bot",
        "pickupOrDropOffOrDestoryForCredit": "CustomerDropOff",
        "alternativeEmail": order_info.get("customerEmail", ""),
        "alternativePhone": order_info.get("customerPhone", ""),
        "billingAddress": _build_billing_address(order_info.get("billingAddress", {}), order_info),
        "orderLines": [_build_create_order_line(line, order_info, verify_auth_response)],
        "verifyRequest": _build_verify_request(verify_auth_data),
        "textOptIn": ""
    }


def _build_billing_address(address_data: Dict[str, Any], order_info: Dict[str, Any]) -> Dict[str, Any]:
    """Build billing address object according to example payload."""
    return {
        "firstName": address_data.get("firstName", ""),
        "lastName": address_data.get("lastName", ""),
        "addressLine1": address_data.get("addressLine1", ""),
        "addressLine2": address_data.get("addressLine2"),
        "AddressLine3": "NA",
        "AddressLine4": "NA",
        "AddressLine5": "NA",
        "AddressLine6": "NA",
        "city": address_data.get("city", ""),
        "state": address_data.get("state", ""),
        "country": address_data.get("country", ""),
        "zipCode": address_data.get("zipCode", ""),
        "emailID": order_info.get("customerEmail", ""),
        "alternateEmailID": order_info.get("customerEmail", ""),
        "mobilePhone": order_info.get("customerPhone", ""),
        "adressID": "123",  # Note: keeping the typo from API
        "personID": "234",
        "taxGeoCode": "3456"
    }


def _build_create_order_line(line: Dict[str, Any], order_info: Dict[str, Any],
                             verify_auth_response: Dict[str, Any]) -> Dict[str, Any]:
    """Build order line for create return payload."""
    # Get resolution response for this line
    resolution_responses = verify_auth_response.get("resolutionResponses", [])
    resolution_response = resolution_responses[0] if resolution_responses else {}
    resolution_data = resolution_response.get("resolutionResponse", {})

    # Get authorization info
    verify_auth_data = verify_auth_response.get("verifyAuthResponse", {})
    item_auth_list = verify_auth_data.get("itemAuthorizationList", [])
    item_auth = item_auth_list[0] if item_auth_list else {}

    # refundInformation may be null if order is not eligible (should be caught by validation)
    # linePriceInfo is used as fallback
    refund_info = line.get("refundInformation") or {}
    line_price_info = line.get("linePriceInfo") or {}

    # Get pricing with fallback: refundInformation → linePriceInfo → 0
    unit_price = refund_info.get("unitPrice") or line_price_info.get("unitPrice", 0)
    shipping_cost = refund_info.get("shippingCost") or line_price_info.get("shippingCost", 0)
    sales_tax = refund_info.get("estSalesTax") or line_price_info.get("salesTax", 0)
    shipping_tax = refund_info.get("estShippingTax") or line_price_info.get("shippingTax", 0)

    return {
        "lineNumber": line.get("orderLineNumber", 1),
        "returnQty": item_auth.get("quantity", 1),
        "extnSkuCode": line.get("extnSkuCode", ""),
        "returnReasonCode": "14",  # Default reason code
        "itemDescription": line.get("description", ""),
        "systemNotes": _build_system_notes(line, resolution_response, order_info, item_auth),
        "rtvPolicyId": resolution_data.get("disposition", {}).get("dispositionCd", 9),
        "rtvPolicyName": resolution_data.get("disposition", {}).get("dispositionText",
                                                                    "RETURN FOR CREDIT (NON-DEFECTIVE)"),
        "lineReturnInfo": _build_line_return_info(line, resolution_response),
        "unitPrice": unit_price,
        "shippingCost": shipping_cost,
        "estSalesTax": sales_tax,
        "estShippingTax": shipping_tax,
        "vendorAddress": _build_vendor_address(resolution_data),
        "pickupOrDropOff": "CustomerDropOff",
        "tenderType": "OT",
        "storeCreditType": "NA",
        "shippingAddress": _build_shipping_address(line.get("shippingAddress", {}), order_info),
        "physicalGiftCardAddress": {},
        "vendorName": line.get("vendorName", ""),
        "rma": "",  # Will be populated by API
        "carrier": line.get("carrier", ""),
        "weight": str(line.get("itemWeight", "")),
        "destroy": "N",
        "shippingServiceDestroyFlag": "N",
        "shouldDoShipping": resolution_response.get("shouldDoShipping", True)
    }


def _build_system_notes(line: Dict[str, Any], resolution_response: Dict[str, Any],
                        order_info: Dict[str, Any], item_auth: Dict[str, Any]) -> str:
    """Build system notes according to example format."""
    line_number = line.get("orderLineNumber", 1)
    carrier = resolution_response.get("carrier", "UPS")
    refund_amount = item_auth.get("refundAmount")
    phone = order_info.get("customerPhone", "")

    # Get vendor address from resolution response
    resolution_data = resolution_response.get("resolutionResponse", {})
    ship_to = resolution_data.get("shipToAddress", {})
    ship_to_name = ship_to.get("shipToName", "")
    address_line1 = ship_to.get("addressLine1", "")
    address_line2 = ship_to.get("addressLine2", "")
    city = ship_to.get("city", "PITTSTON")
    phone_info = ship_to.get("phoneNumber", {})
    vendor_phone = f"{phone_info.get('areaCode', '')}{phone_info.get('phoneNumber', '')}"
    state = ship_to.get("stateCode", "")
    postal_code = ship_to.get("postalCode", "")

    return (f"For Line Number:{line_number}</br>"
            f"Return Carrier:{carrier}</br>"
            f"Total Refund Amount (note completed amount may be different): ${refund_amount}</br>"
            f"Phone:{phone}</br>"
            f"RTV address:{ship_to_name},{address_line1},{address_line2},{city},{vendor_phone},{state},{postal_code}</br>"
            f"Supervisor Override: N </br>")


def _build_line_return_info(line: Dict[str, Any], resolution_response: Dict[str, Any]) -> Dict[str, Any]:
    """Build line return info object."""
    resolution_data = resolution_response.get("resolutionResponse", {})

    return {
        "state": line.get("shippingAddress", {}).get("state", ""),
        "earlyRefundPreReturn": "Y" if resolution_response.get("earlyRefundPreReturn", False) else "N",
        "earlyRefundPostReturn": "Y" if resolution_response.get("earlyRefundPostReturn", False) else "N",
        "refundType": "OT",
        "chargeReturnFreightFee": "N",
        "refundOriginalShipping": "Y",
        "isHazmatFlag": "Y" if resolution_response.get("hazmat", False) else "N",
        "returnDispCode": resolution_data.get("disposition", {}).get("dispositionCd", 9),
        "rtvTokenID": resolution_data.get("tokenId", ""),
        "storeCreditType": "NA",
        "fulfillmentFailure": "N",
        "infoNeededWL": "Y" if resolution_response.get("infoNeeded", False) else "N",
        "escalationNeededWL": "Y" if resolution_response.get("escalationNeeded", False) else "N",
        "wlReasonDesc": " ",
        "numberOfBoxes": 1,
        "popRequired": "N",
        "trustedCheckInReq": "Y" if resolution_data.get("trustedCheckInFlg") == "Y" else "N"
    }


def _build_vendor_address(resolution_data: Dict[str, Any]) -> Dict[str, Any]:
    """Build vendor address from resolution response."""
    ship_to = resolution_data.get("shipToAddress", {})
    phone_info = ship_to.get("phoneNumber", {})
    vendor_phone = f"{phone_info.get('areaCode', '')}{phone_info.get('phoneNumber', '')}"

    return {
        "contactName": ship_to.get("shipToName", ""),
        "addressLine1": ship_to.get("addressLine1", ""),
        "addressLine2": ship_to.get("addressLine2", ""),
        "city": ship_to.get("city", ""),
        "state": ship_to.get("stateCode", ""),
        "country": ship_to.get("countryCode", ""),
        "zipCode": ship_to.get("postalCode", ""),
        "mobilePhone": vendor_phone
    }


def _build_shipping_address(address_data: Dict[str, Any], order_info: Dict[str, Any]) -> Dict[str, Any]:
    """Build shipping address object."""
    return {
        "firstName": address_data.get("firstName", ""),
        "lastName": address_data.get("lastName", ""),
        "addressLine1": address_data.get("addressLine1", ""),
        "addressLine2": address_data.get("addressLine2"),
        "city": address_data.get("city", ""),
        "state": address_data.get("state", ""),
        "country": address_data.get("country", "US"),
        "zipCode": address_data.get("zipCode", ""),
        "emailID": order_info.get("customerEmail", ""),
        "mobilePhone": order_info.get("customerPhone", ""),
        "alternateEmailID": order_info.get("customerEmail", "")
    }


def _build_verify_request(verify_auth_data: Dict[str, Any]) -> Dict[str, Any]:
    """Build verify request according to example."""
    return {
        "agentId": "CDA11",
        "requestType": "FINALIZE",
        "authTransactionId": verify_auth_data.get("authTransactionId", "")
    }
