import os
import logging
import requests
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from google.adk.tools import ToolContext
from ..utils import authenticated, ClientConfig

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
    """Retrieves detailed product information by exact product ID/internet number.

    **SPECIFIC USE ONLY** - Use this tool ONLY when:
    - Customer provides an exact internet number/SKU (e.g., "Internet #301688589")
    - Customer references a specific product ID from their order
    - You have an exact product identifier from a previous search result

    **DO NOT use this tool for**:
    - General product searches → use `search_products_by_name` instead
    - Keyword searches → use `search_products_by_name` instead
    - "I'm looking for X" queries → use `search_products_by_name` instead

    This tool provides detailed information about ONE specific product when you
    have its exact identifier. For browsing/searching, use search_products_by_name.

    **CUSTOMER INTERACTION FLOW**:
    1. Customer provides exact internet number ("Internet #301688589")
       OR you have product_id from previous search
    2. Ask for their zipcode if not already known
    3. Call this tool with product_id and zipcode
    4. Present availability and pricing for stores near their zipcode

    IMPORTANT:
    - Requires exact product ID - won't work with product names or keywords
    - DO NOT expose raw product IDs or store IDs to customers
    - Use product/brand names when communicating with customers

    Args:
        product_id (str): The exact product identifier (SKU/Internet Number).
            Example: "301688589"
        zipcode (str): Customer's zipcode to check local availability and pricing.
            Example: "30339"
        tool_context (ToolContext): ADK ToolContext for state management.

    Returns:
        dict: A dictionary containing:
            - success: Whether the lookup succeeded
            - product_id: Product identifier (don't expose to customer)
            - product_name: Name of the product (customer-facing)
            - brand_name: Brand name if available (customer-facing)
            - location_ids: Store IDs where product is available (don't expose)
            - message: Customer-facing formatted summary with pricing and availability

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


class ProductSearchSku(BaseModel):
    """Product SKU from search results"""
    model_config = ConfigDict(populate_by_name=True)

    product_id: Optional[str] = Field(None, alias="productId", description="Product ID")
    item_id: Optional[str] = Field(None, alias="itemId", description="Item ID")
    score: Optional[float] = Field(None, description="Search relevance score")
    info: Optional[dict] = Field(None, description="Product info including brandName, productLabel, modelNumber, productType, imageId")
    selling_channels: Optional[list[str]] = Field(None, alias="sellingChannels", description="Available selling channels")
    rank: Optional[int] = Field(None, description="Search result rank")


class SearchReport(BaseModel):
    """Search metadata"""
    model_config = ConfigDict(populate_by_name=True)

    total_products: Optional[int] = Field(None, alias="totalProducts", description="Total products found")
    keyword: Optional[str] = Field(None, description="Search keyword used")


class ProductSearchResponse(BaseModel):
    """Product search response model"""
    model_config = ConfigDict(populate_by_name=True)

    search_report: Optional[SearchReport] = Field(None, alias="searchReport", description="Search metadata")
    skus: Optional[list[ProductSearchSku]] = Field(None, description="List of matching products")
    request_id: Optional[str] = Field(None, alias="requestId", description="Request ID")
    status: Optional[int] = Field(None, description="Response status code")


@authenticated('product_client', config_factory=_get_product_client_config)
def search_products_by_name(product_query: str, store_id: str, tool_context: ToolContext, **kwargs) -> dict:
    """Search for products by name, keyword, or brand at a specific store.

    **PRIMARY PRODUCT SEARCH TOOL** - Use this as your default product search for:
    - Vague customer queries ("I need a hammer", "looking for paint")
    - Keyword searches ("drill", "lumber", "outdoor furniture")
    - Brand searches ("DeWalt tools", "Milwaukee products")
    - General product exploration

    This is a one-size-fits-all search that handles fuzzy matching and returns
    ranked results by relevance. Works for almost any customer product query.

    **DO NOT use this tool if**:
    - Customer has an exact internet/SKU number → use `get_product_by_id` instead

    **CUSTOMER INTERACTION FLOW**:
    1. Customer asks about product (e.g., "Do you have hammers?")
    2. Ask for their zipcode if not already known
    3. Call `search_stores_by_zipcode` with zipcode to find nearest store
    4. Extract store_id from results (internal use only - don't expose to customer)
    5. Call this tool with product_query and store_id
    6. Present results using customer-friendly names (never mention store IDs)

    IMPORTANT:
    - Customers don't know store IDs - always get it from zipcode first
    - DO NOT expose raw product IDs or store IDs to customers
    - Use product names and brand names when talking to customers
    - If customer asks about specific store, use that store's ID

    Args:
        product_query (str): Product name, keyword, or brand to search for.
            Examples: "hammer", "DeWalt drill", "red paint", "Milwaukee"
        store_id (str): Home Depot store ID (obtained from search_stores_by_zipcode).
            Format: 4-digit string like "0121". Customer won't provide this directly.
        tool_context (ToolContext): ADK ToolContext for state management.

    Returns:
        dict: A dictionary containing:
            - success (bool): Whether the search succeeded
            - keyword (str): The search query used
            - store_id (str): Store ID searched (don't expose to customer)
            - product_count (int): Number of products returned (top 3)
            - total_results (int): Total matching products in catalog
            - products (list): List of formatted product dictionaries, each with:
                - product_id (str): Internal product ID (don't expose)
                - item_id (str): Internal item ID (don't expose)
                - brand (str): Brand name (customer-facing)
                - name (str): Product name (customer-facing)
                - model_number (str): Model number if available
                - rank (int): Search result ranking position
                - score (float): Relevance score
            - message (str): Customer-facing formatted summary

    Raises:
        requests.HTTPError: If API request fails
        ValidationError: If response validation fails
    """
    logger.info(f"Searching products by name: query='{product_query}', store_id={store_id}")
    auth_headers = kwargs.get('auth_headers', {})

    # Extract session ID using defensive pattern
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
            f"{BASE_URL}/api/v2/products/search/{product_query}",
            params={"storeId": store_id},
            headers={**auth_headers, "sessionId": session_id},
            timeout=15
        )
        response.raise_for_status()

        search_results = ProductSearchResponse.model_validate(response.json())

        # Store full data in state for reference
        tool_context.state['last_product_search'] = search_results.model_dump()
        logger.info(f"Successfully searched products for '{product_query}' at store {store_id}")

        skus = search_results.skus or []
        total_products = search_results.search_report.total_products if search_results.search_report else 0

        if not skus:
            return {
                "success": False,
                "keyword": product_query,
                "store_id": store_id,
                "products": [],
                "message": f"No products found for '{product_query}' at store {store_id}"
            }

        # Format top 3 products for display
        formatted_products = []
        for sku in skus[:3]:
            info = sku.info or {}
            brand_name = info.get("brandName", "")
            product_label = info.get("productLabel", "Unknown Product")
            model_number = info.get("modelNumber", "")

            formatted_product = {
                "product_id": sku.product_id,
                "item_id": sku.item_id,
                "brand": brand_name,
                "name": product_label,
                "model_number": model_number,
                "rank": sku.rank,
                "score": sku.score
            }
            formatted_products.append(formatted_product)

        # Build message
        if len(formatted_products) == 1:
            prod = formatted_products[0]
            message = f"Found 1 product at store {store_id}:\n{prod['brand']} {prod['name']}"
            if prod.get('model_number'):
                message += f" (Model: {prod['model_number']})"
        else:
            product_list = []
            for prod in formatted_products:
                if prod['brand']:
                    product_list.append(f"- {prod['brand']} {prod['name']}")
                else:
                    product_list.append(f"- {prod['name']}")
            message = (
                f"Found {len(formatted_products)} products at store {store_id}:\n" +
                "\n".join(product_list)
            )

        message += f"\n\nTotal results: {total_products}. Full details stored in memory."

        return {
            "success": True,
            "keyword": product_query,
            "store_id": store_id,
            "product_count": len(formatted_products),
            "total_results": total_products,
            "products": formatted_products,
            "message": message
        }

    except Exception as e:
        logger.error(f"Error searching products by name '{product_query}': {e}")
        return {
            "success": False,
            "error": str(e),
            "message": f"Unable to search for products matching '{product_query}'"
        }