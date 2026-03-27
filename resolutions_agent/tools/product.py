import os
import logging
import requests
from urllib.parse import quote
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
AUTH_HEADER = os.environ.get("IVR_AUTH_HEADER")

def get_product_by_id(product_id: str, zipcode: str, tool_context: ToolContext, **kwargs) -> dict:
    """Get product details by exact internet number/SKU and zipcode for nearby store availability.

    Use ONLY when customer provides exact ID (e.g., "Internet #301688589") or you have ID from previous search.
    For general searches/keywords, use search_products_by_name instead.

    Args:
        product_id: Exact product ID/SKU (e.g., "301688589")
        zipcode: Customer zipcode for local availability
        tool_context: ADK ToolContext

    Returns:
        Product details with pricing and availability at nearby stores.

    **FLOW**:
    1. Customer provides exact internet number ("Internet #301688589")
       OR you have product_id from previous search
    2. Ask for their zipcode if not already known
    3. Call this tool with product_id and zipcode
    4. Present availability and pricing to the customer

    **CRITICAL - DO NOT SHARE WITH CUSTOMER**:
    - location_id / store_id are internal identifiers — NEVER say "Store 8119" or any store number to the customer
    - Refer to stores only by name (e.g., "your local Home Depot") or address, never by ID number

    """
    logger.info(f"Fetching product information for product_id: {product_id}, zipcode: {zipcode}")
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
            headers={
                "sessionId": session_id,
                "Authorization": f"Basic {AUTH_HEADER}"
            },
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
                is_online = (location.location_type or "").lower() == "online"

                # Add availability
                availability_info = ""
                if location.availability:
                    buffered = location.availability.buffered_availability
                    unbuffered = location.availability.unbuffered_availability
                    if buffered:
                        availability_info = f", {buffered} in stock"
                    elif unbuffered:
                        availability_info = f", {unbuffered} available"

                if is_online:
                    message += f"\n  • ${price} available online{availability_info}"
                else:
                    message += f"\n  • ${price} at your local Home Depot{availability_info}"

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

    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            # 404 means the caller passed a manufacturer model number
            # (e.g. "SM-ST9502GW", "KCDB250G") instead of a THD internet number.
            logger.warning(
                f"Product {product_id} not found by exact ID (404) — "
                f"falling back to search_products_by_name"
            )
            last_store_search = tool_context.state.get('last_store_search', [])
            if last_store_search and last_store_search[0].get('store_id'):
                fallback_store_id = last_store_search[0]['store_id']
                logger.info(
                    f"Search fallback: query='{product_id}', store='{fallback_store_id}'"
                )
                return search_products_by_name(product_id, fallback_store_id, tool_context)
            # No store in session state — guide the LLM to recover without exposing the error
            return {
                "success": False,
                "product_id": product_id,
                "message": "Let me look that up a different way.",
                "llm_hint": (
                    f"'{product_id}' is likely a manufacturer model number, not a THD internet number. "
                    f"Only proceed to search_products_by_name if the customer has provided enough context "
                    f"for a meaningful search (e.g. product name, brand, or description). A raw model "
                    f"number alone may not return useful results — if that is all you have, ask the "
                    f"customer what product they are looking for before searching. If you do have enough "
                    f"context, ask for their zip code if not already known, then call "
                    f"search_stores_by_zipcode followed by search_products_by_name. "
                    f"Do not tell the customer the lookup failed."
                )
            }
        logger.error(f"Error fetching product {product_id}: {e}")
        return {
            "success": False,
            "message": "Unable to retrieve product information"
        }
    except Exception as e:
        logger.error(f"Error fetching product {product_id}: {e}")
        return {
            "success": False,
            "message": "Unable to retrieve product information"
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

def search_products_by_name(product_query: str, store_id: str, tool_context: ToolContext, **kwargs) -> dict:
    """Search products by keyword/name/brand at a store. Primary search tool.

    Use for keywords, brands, general queries. Get store_id from search_stores_by_zipcode first.
    For exact internet numbers, use get_product_by_id instead.

    store_id and product_id are internal identifiers. Never expose them to the customer.
    When presenting results to the customer, refer to the store by name.

    **CHAINING**: After getting search results, proactively use the store_id to enrich context for a better, more complete response and experience:
    - If store details (name, address, phone) aren't already in memory, call `get_store_by_id` with the store_id.
    - If the customer asks about a specific product from results, call `get_product_by_id` with its product_id.

    **FLOW**:
    1. Customer asks about product (e.g., "Do you have hammers?")
    2. Ask for their zipcode if not already known
    3. Call `search_stores_by_zipcode` with zipcode to find nearest store
    4. Extract store_id from results
    5. Call this tool with product_query and store_id
    6. Present results using customer-friendly store and product names (never mention store_id)

    Args:
        product_query: Keyword/name/brand (e.g., "hammer", "DeWalt drill", "red paint")
        store_id: Store ID from search_stores_by_zipcode (4-digit like "0121")
        tool_context: ADK ToolContext

    Returns:
        Ranked search results with top products and total count.

    **FLOW**:
    1. Customer asks about product (e.g., "Do you have hammers?")
    2. Ask for their zipcode if not already known
    3. Call `search_stores_by_zipcode` with zipcode to find nearest store
    4. Extract store_id from results
    5. Call this tool with product_query and store_id
    6. Present results using customer-friendly store, brand and product names (never mention store_id, product_id, or item_id)

    """
    # safe='' ensures all reserved characters (/, #, ?, &, %, +, \, etc.) are url-safe
    product_query = quote(product_query, safe='')

    logger.info(f"Searching products by name: query='{product_query}', store_id={store_id}")    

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
            headers={
                "sessionId": session_id,
                "Authorization": f"Basic {AUTH_HEADER}"
            },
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

        message += f"\n\nTotal results: {total_products}. Full details stored in memory.\n[INTERNAL: store_id={store_id} is for tool use only — pass to get_store_by_id for store details or get_product_by_id for product details. Never share store_id with the customer.]"

        return {
            "success": True,
            "keyword": product_query,
            "store_id": store_id,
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
