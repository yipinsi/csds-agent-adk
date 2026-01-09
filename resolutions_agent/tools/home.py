import os
import logging
import requests
from pydantic import BaseModel, Field, ConfigDict, ValidationError
from typing import List, Optional
from google.adk.tools import ToolContext
from ..utils import authenticated, ClientConfig, AuthManager

logger = logging.getLogger(__name__)

class RefundInformation(BaseModel):
    merchandiseTotal: Optional[float] = None
    
    class Config:
        extra = "allow"

class OrderLine(BaseModel):
    returnQty: int
    returnableQty: int
    vendorName: str
    orderedQty: int
    returnEligible: bool
    supervisorOverride: bool
    policyWindowDays: int
    derivedFulfillmentType: str
    manufacturerName: str
    description: str
    returnWindowElapseDays: int
    refundInformation: Optional[RefundInformation] = None
    carrier: Optional[str] = None
    
    class Config:
        extra = "allow"

class OrderData(BaseModel):
    orderLines: List[OrderLine]
    
    class Config:
        extra = "allow"
    
# API Configuration
BASE_URL = os.environ.get("RETURNS_API_BASE")
CLIENT_ID = os.environ.get("RETURNS_CLIENT_ID")
CLIENT_SECRET = os.environ.get("RETURNS_CLIENT_SECRET")
TOKEN_URL = os.environ.get("RETURNS_IDENTITY_SERVICE")
SCOPE = os.environ.get("RETURNS_SCOPE")

def _get_home_client_config() -> ClientConfig:
    """Factory function to create home client configuration."""
    if not all([CLIENT_ID, CLIENT_SECRET, TOKEN_URL, SCOPE]):
        raise ValueError("Returns API configuration missing. Required: RETURNS_CLIENT_ID, RETURNS_CLIENT_SECRET, RETURNS_TOKEN_URL, RETURNS_SCOPE")
    return ClientConfig(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        scopes=[SCOPE],
        token_url=TOKEN_URL
    )

@authenticated('home_client', config_factory=_get_home_client_config)
def get_return_eligibility(order_id: str, tool_context: ToolContext, **kwargs) -> dict:
    """Retrieves return eligibility information for an order.

    Use this tool when a customer asks about return eligibility for their order,
    wants to know which items are returnable, or needs details about return windows,
    quantities, and refund information.

    Args:
        order_id (str): The unique identifier for the order.

    Returns:
        dict: A dictionary containing:
            - orderLines: List of order line items with details:
                - returnQty: Quantity being returned
                - returnableQty: Quantity eligible for return
                - vendorName: Vendor name
                - orderedQty: Quantity originally ordered
                - returnEligible: Whether item is eligible for return
                - supervisorOverride: Whether supervisor override is applied
                - policyWindowDays: Return policy window in days
                - derivedFulfillmentType: Fulfillment type
                - manufacturerName: Manufacturer name
                - description: Item description
                - returnWindowElapseDays: Days elapsed in return window
                - refundInformation: Refund details including merchandise total
                - carrier: Shipping carrier (optional)

    Raises:
        requests.HTTPError: If API request fails
        ValidationError: If response validation fails
    """
    logger.info(f"Fetching return eligibility for order_id: {order_id}")
    auth_headers = kwargs.get('auth_headers', {})

    response = requests.get(
        f"{BASE_URL}/aggeregate-orderdetails/{order_id}",
        headers={**auth_headers, "Content-Type": "application/json"},
        timeout=15
    )
    response.raise_for_status()

    product_info = OrderData.model_validate(response.json())   
    order_info = {
        "orderLines": [{
            "returnEligible": line.returnEligible,
            "returnableQty": line.returnableQty,
            "returnQty": line.returnQty,
            "vendorName": line.vendorName,
            "orderedQty": line.orderedQty,
            "supervisorOverride": line.supervisorOverride,
            "policyWindowDays": line.policyWindowDays,
            "derivedFulfillmentType": line.derivedFulfillmentType,
            "manufacturerName": line.manufacturerName,
            "description": line.description,
            "returnWindowElapseDays": line.returnWindowElapseDays
            } for line in product_info.orderLines]
    } 
    logger.info(f"Successfully retrieved return eligibility for {order_id}")
    return order_info