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
    vendorName: Optional[str] = None
    orderedQty: int
    returnEligible: bool
    supervisorOverride: bool
    policyWindowDays: int
    derivedFulfillmentType: str
    manufacturerName: Optional[str] = None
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
    """Check return eligibility for an order's items.

    Args:
        order_id: Order ID
        tool_context: ADK ToolContext

    Returns:
        Eligibility status, returnable quantity, return window for each item.
    """
    logger.info(f"Fetching return eligibility for order_id: {order_id}")
    auth_headers = kwargs.get('auth_headers', {})

    try:
        response = requests.get(
            f"{BASE_URL}/aggeregate-orderdetails/{order_id}",
            headers={**auth_headers, "Content-Type": "application/json"},
            timeout=15
        )
        response.raise_for_status()

        product_info = OrderData.model_validate(response.json())

        order_lines = [{
            "is_eligible": line.returnEligible and line.policyWindowDays > 0 and not line.supervisorOverride,
            "returnable_quantity": line.returnableQty,
            "ordered_quantity": line.orderedQty,
            "return_policy_window_days": f"{line.policyWindowDays - line.returnWindowElapseDays} days remaining",
            "product_description": f"{line.manufacturerName or 'generic manufacturer'}, {line.description}",
        } for line in product_info.orderLines]

        # Store full data in state for reference
        tool_context.state['last_return_eligibility'] = {"orderLines": order_lines}
        logger.info(f"Successfully retrieved return eligibility for {order_id}")

        # Build customer-facing message
        eligible_count = sum(1 for line in order_lines if line["is_eligible"])
        total_count = len(order_lines)

        if eligible_count == 0:
            message = f"None of the {total_count} item(s) in this order are currently eligible for return."
        elif eligible_count == total_count:
            message = f"All {total_count} item(s) in this order are eligible for return."
        else:
            message = f"{eligible_count} of {total_count} item(s) in this order are eligible for return."

        message += "\n\nFull return eligibility details stored in memory."

        return {
            "success": True,
            "orderLines": order_lines,
            "message": message
        }

    except Exception as e:
        logger.error(f"Error fetching return eligibility for order {order_id}: {e}")
        return {
            "success": False,
            "error": str(e),
            "message": f"Unable to retrieve return eligibility information for order {order_id}"
        }