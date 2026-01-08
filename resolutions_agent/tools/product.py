import os
import logging
import requests
from pydantic import BaseModel, Field, ConfigDict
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

    IMPORTANT:
    - DO NOT expose raw product IDs or store IDs to customers - use product/brand names

    Args:
        product_id (str): The unique identifier for the product (SKU/Item ID).
        zipcode (str): The customer's zipcode to check local availability and pricing.

    Returns:
        dict: A dictionary containing:
            - success: Whether the lookup succeeded
            - product_id: Product identifier (given by customer)
            - product_name: Name of the product
            - brand_name: Brand name (if available)
            - location_ids: Store IDs where product is available (don't expose to customer)
            - message: Customer-facing formatted summary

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

    try:
        response = requests.get(
            f"{BASE_URL}/api/v1/product/{product_id}",
            params={"zipCode": zipcode},
            headers={**auth_headers, "sessionId": session_id},
            timeout=15
        )
        response.raise_for_status()

        product_info = ProductInfoResponse.model_validate(response.json())

        # Store full data in state for reference
        tool_context.state['last_product_lookup'] = product_info.model_dump()
        logger.info(f"Successfully retrieved product information for {product_id}")

        # Build formatted message
        product_name = product_info.product_name or "Unknown Product"
        brand = product_info.brand_name or ""
        product_url = product_info.product_url or ""

        # Build brand/name line
        if brand:
            message = f"{brand} {product_name}"
        else:
            message = f"{product_name}"

        # Add location and price info
        locations = product_info.locations or []
        location_ids = []
        if locations:
            for location in locations:
                location_id = location.location_id or "Unknown"
                location_ids.append(location_id)
                price = location.price or "Price unavailable"

                # Add availability
                availability_info = ""
                if location.availability:
                    buffered = location.availability.buffered_availability
                    unbuffered = location.availability.unbuffered_availability
                    if buffered:
                        availability_info = f", {buffered} in stock"
                    elif unbuffered:
                        availability_info = f", {unbuffered} available"

                message += f"\n  • ${price} at Store {location_id}{availability_info}"

        # Add URL if available
        if product_url:
            message += f"\n  • View online: {product_url}"

        if product_info.assembly_required:
            message += "\n  • Assembly required"

        message += "\n\nFull product details stored in memory."

        return {
            "success": True,
            "product_id": product_id,
            "product_name": product_name,
            "brand_name": brand or None,
            "location_ids": location_ids,
            "message": message
        }

    except Exception as e:
        logger.error(f"Error fetching product {product_id}: {e}")
        return {
            "success": False,
            "message": f"Unable to retrieve product information"
        }