import os
import logging
import requests
from pydantic import BaseModel, Field, ConfigDict, ValidationError
from typing import Optional
from google.adk.tools import ToolContext
from ..utils import authenticated, ClientConfig, AuthManager

logger = logging.getLogger(__name__)

class Availability(BaseModel):
    """Availability information"""
    model_config = ConfigDict(populate_by_name=True)
    
    buffered_availability: Optional[str] = Field(None, alias="bufferedAvailability", description="Buffered availability quantity")
    unbuffered_availability: Optional[str] = Field(None, alias="unbufferedAvailability", description="Unbuffered availability quantity")


class Location(BaseModel):
    """Location information for a product"""
    model_config = ConfigDict(populate_by_name=True)
    
    location_id: Optional[str] = Field(None, alias="locationId", description="Unique identifier for the location")
    location_type: Optional[str] = Field(None, alias="locationType", description="Type of location (store, warehouse, etc.)")
    price: Optional[str] = Field(None, description="Price at this location")
    availability: Optional[Availability] = Field(None, description="Availability information at this location")


class ProductInfoResponse(BaseModel):
    """Product information response model"""
    model_config = ConfigDict(populate_by_name=True)
    
    item_id: Optional[str] = Field(None, alias="itemId", description="The item identifier")
    product_type: Optional[str] = Field(None, alias="productType", description="Type of the product")
    product_name: Optional[str] = Field(None, alias="productName", description="Name of the product")
    brand_name: Optional[str] = Field(None, alias="brandName", description="Brand name")
    product_image_url: Optional[str] = Field(None, alias="productImageURL", description="URL to the product image")
    product_url: Optional[str] = Field(None, alias="productURL", description="URL to the product page")
    uom: Optional[str] = Field(None, description="Unit of measure")
    supplemental_dimensions: Optional[dict[str, str]] = Field(None, alias="supplementalDimensions", description="Additional dimensional information")
    assembly_required: Optional[bool] = Field(None, alias="assemblyRequired", description="Whether assembly is required")
    pdf_resources: Optional[dict[str, str]] = Field(None, alias="pdfResources", description="PDF resource links")
    colors: Optional[dict[str, str]] = Field(None, description="Available colors")
    protection_plan_super_sku: Optional[str] = Field(None, alias="protectionPlanSuperSku", description="Protection plan super SKU")
    selling_channels: Optional[list[str]] = Field(None, alias="sellingChannels", description="Channels where the product is sold")
    locations: Optional[list[Location]] = Field(None, description="Available locations for the product")
    special_order: Optional[bool] = Field(None, alias="specialOrder", description="Whether this is a special order item")


# API Configuration
BASE_URL = os.environ.get("PRODUCT_BASE_URL")
CLIENT_ID = os.environ.get("PRODUCT_CLIENT_ID")
CLIENT_SECRET = os.environ.get("PRODUCT_CLIENT_SECRET")
TOKEN_URL = os.environ.get("PRODUCT_TOKEN_URL")
SCOPE = os.environ.get("PRODUCT_SCOPE")

auth_manager = AuthManager()

def _get_product_client_config() -> ClientConfig:
    """Factory function to create product client configuration."""
    if not all([CLIENT_ID, CLIENT_SECRET, TOKEN_URL, SCOPE]):
        raise ValueError("Product API configuration missing. Required: PRODUCT_CLIENT_ID, PRODUCT_CLIENT_SECRET, PRODUCT_TOKEN_URL, PRODUCT_SCOPE")
    return ClientConfig(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        scopes=[SCOPE],
        token_url=TOKEN_URL
    )

@authenticated('product_client', config_factory=_get_product_client_config)
def get_product_by_id(product_id: str, zipcode: str, tool_context: ToolContext, **kwargs) -> dict:
    """Retrieves detailed product information including availability by product ID and zipcode.

    Use this tool when a customer asks about a specific product, needs to check
    product availability, pricing, or wants product details. The product ID
    is typically mentioned in order details or can be extracted from customer
    queries about specific items.

    Args:
        product_id (str): The unique identifier for the product (SKU/Item ID).
        zipcode (str): The customer's zipcode to check local availability and pricing.

    Returns:
        dict: A dictionary containing:
            - item_id: Product identifier
            - product_name: Name of the product
            - brand_name: Brand name
            - product_image_url: URL to product image
            - product_url: Link to product page
            - price: Price information
            - locations: List of store locations with availability
            - assembly_required: Whether assembly is needed
            - special_order: Whether it's a special order item
            - And other product details

    Raises:
        requests.HTTPError: If API request fails
        ValidationError: If response validation fails
    """
    logger.info(f"Fetching product information for product_id: {product_id}, zipcode: {zipcode}")
    auth_headers = kwargs.get('auth_headers', {})

    # Extract session ID using defensive pattern to handle ADK API changes
    session_id = 'default-session'
    invocation_context = getattr(tool_context, '_invocation_context', None) or getattr(
        tool_context, 'invocation_context', None
    )
    if invocation_context:
        session = getattr(invocation_context, 'session', None)
        if session:
            session_id = session.id if hasattr(session, 'id') else str(session)

    response = requests.get(
        f"{BASE_URL}/api/v1/product/{product_id}",
        params={"zipCode": zipcode},
        headers={**auth_headers, "sessionId": session_id},
        timeout=15
    )
    response.raise_for_status()

    product_info = ProductInfoResponse.model_validate(response.json())
    tool_context.state['last_product_lookup'] = product_info.model_dump()
    logger.info(f"Successfully retrieved product information for {product_id}")
    return product_info.model_dump()