import requests
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
from google.adk.tools import ToolContext
from ..utils import authenticated, ClientConfig, AuthManager


class Availability(BaseModel):
    """Availability information"""
    buffered_availability: Optional[str] = Field(None, description="Buffered availability quantity")
    unbuffered_availability: Optional[str] = Field(None, description="Unbuffered availability quantity")


class Location(BaseModel):
    """Location information for a product"""
    location_id: Optional[str] = Field(None, description="Unique identifier for the location")
    location_type: Optional[str] = Field(None, description="Type of location (store, warehouse, etc.)")
    price: Optional[str] = Field(None, description="Price at this location")
    availability: Optional[Availability] = Field(None, description="Availability information at this location")


class ProductInfoResponse(BaseModel):
    """Product information response model"""
    item_id: Optional[str] = Field(None, description="The item identifier")
    product_type: Optional[str] = Field(None, description="Type of the product")
    product_name: Optional[str] = Field(None, description="Name of the product")
    brand_name: Optional[str] = Field(None, description="Brand name")
    product_image_url: Optional[str] = Field(None, description="URL to the product image")
    product_url: Optional[str] = Field(None, description="URL to the product page")
    uom: Optional[str] = Field(None, description="Unit of measure")
    supplemental_dimensions: Optional[dict[str, str]] = Field(None, description="Additional dimensional information")
    assembly_required: Optional[bool] = Field(None, description="Whether assembly is required")
    pdf_resources: Optional[dict[str, str]] = Field(None, description="PDF resource links")
    colors: Optional[dict[str, str]] = Field(None, description="Available colors")
    protection_plan_super_sku: Optional[str] = Field(None, description="Protection plan super SKU")
    selling_channels: Optional[list[str]] = Field(None, description="Channels where the product is sold")
    locations: Optional[list[Location]] = Field(None, description="Available locations for the product")
    special_order: Optional[bool] = Field(None, description="Whether this is a special order item")


class ProductSettings(BaseSettings):    
    model_config = SettingsConfigDict(env_prefix='product_', env_file_encoding="utf-8")

    base_url: str 
    client_id: str
    client_secret: str
    token_url: str
    scope: str

config = ProductSettings() # type: ignore

product_client = ClientConfig(
    client_id=config.client_id,
    client_secret=config.client_secret,
    scopes=[config.scope],
    token_url=config.token_url
  )
auth_manager = AuthManager()
auth_manager.register_client('product_client', product_client)

@authenticated('product_client')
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
    """
    auth_headers = kwargs.get('auth_headers', {})
    response = requests.get(
        f"{config.base_url}/api/v1/product/{product_id}",
        params={"zipCode": zipcode},
        headers={**auth_headers,"sessionId": 'hardcoded-session-id'}
    )
    return response.json()