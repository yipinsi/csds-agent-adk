import os
import logging
import requests
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from google.adk.tools import ToolContext
from ..utils import authenticated, ClientConfig

logger = logging.getLogger(__name__)


class Address(BaseModel):
    """The physical address details."""
    model_config = ConfigDict(populate_by_name=True)

    postal_code: str = Field(..., alias="postalCode", description="The postal code (zip code)")
    county: str = Field(..., description="The county")
    state: str = Field(..., description="The state abbreviation")
    country: str = Field(..., description="The country abbreviation")
    city: str = Field(..., description="The city")
    street: str = Field(..., description="The street address")


class StoreHours(BaseModel):
    """Store hours for a specific day."""
    model_config = ConfigDict(populate_by_name=True)

    open: Optional[str] = Field(None, description="Opening time")
    close: Optional[str] = Field(None, description="Closing time")


class StoreSearchResult(BaseModel):
    """Store information returned from search endpoint.

    Required fields match actual API response. Optional fields from Swagger schema
    are included for forward compatibility if API adds them later.
    """
    model_config = ConfigDict(populate_by_name=True)

    # Required fields - actually returned by API
    store_id: str = Field(..., alias="storeId", description="Store ID")
    name: str = Field(..., description="Store name")
    address: Address = Field(..., description="Store address")

    # Optional fields - defined in Swagger but may not be returned
    store_hours: Optional[dict[str, StoreHours]] = Field(None, alias="storeHours", description="Store hours by day")
    distance: Optional[float] = Field(None, description="Distance from search location in miles")
    pro_desk_phone: Optional[str] = Field(None, alias="proDeskPhone", description="Pro desk phone number")
    tool_rental_phone: Optional[str] = Field(None, alias="toolRentalPhone", description="Tool rental phone number")
    curbside_pickup_hours: Optional[dict[str, StoreHours]] = Field(None, alias="curbsidePickupHours", description="Curbside pickup hours")


class StoreSearchResponse(BaseModel):
    """Response wrapper for store search endpoint."""
    model_config = ConfigDict(populate_by_name=True)

    stores: list[StoreSearchResult] = Field(..., description="List of stores matching search criteria")


class BusinessEntityProperties(BaseModel):
    """Additional business entity properties and services."""
    model_config = ConfigDict(populate_by_name=True)

    curbside_available: Optional[bool] = Field(None, alias="curbsideAvailable", description="Whether curbside pickup is available")
    tool_rental: Optional[bool] = Field(None, alias="toolRental", description="Whether tool rental is available")
    penske: Optional[bool] = Field(None, description="Whether Penske services are available")
    key_cutting: Optional[bool] = Field(None, alias="keyCutting", description="Whether key cutting is available")
    propane: Optional[bool] = Field(None, description="Whether propane is available")
    url: Optional[str] = Field(None, description="Store URL path")
    tool_rental_phone: Optional[str] = Field(None, alias="toolRentalPhone", description="Phone number for tool rental")


class StoreInfo(BaseModel):
    """Detailed information about a single store."""
    model_config = ConfigDict(populate_by_name=True)

    id: Optional[str] = Field(None, description="Store ID")
    business_entity_id: str = Field(..., alias="businessEntityId", description="Business entity identifier")
    name: str = Field(..., description="The name of the store")
    phone: str = Field(..., description="The main phone number of the store")
    address: Address = Field(..., description="The physical address of the store")
    time_zone_id: Optional[str] = Field(None, alias="timeZoneId", description="The timezone identifier")
    business_entity_type: Optional[str] = Field(None, alias="businessEntityType", description="Type of business entity")
    is_store_open_override: Optional[bool] = Field(None, alias="isStoreOpenOverride", description="Store open override flag")
    updated_date: Optional[str] = Field(None, alias="updatedDate", description="Last updated date")
    schedule: Optional[list[str]] = Field(None, description="Store hours schedule (7 days, Sunday-Saturday)")
    schedule_string: Optional[list[str]] = Field(None, alias="scheduleString", description="Store hours schedule as strings")
    business_entity_properties: Optional[BusinessEntityProperties] = Field(None, alias="businessEntityProperties", description="Additional business properties")
    is_store_open: Optional[bool] = Field(None, alias="isStoreOpen", description="Whether the store is currently open")
    today: Optional[str] = Field(None, description="Current day of week")
    today_business_hours: Optional[str] = Field(None, alias="todayBusinessHours", description="Today's business hours")


# API Configuration
STORE_BASE_URL = os.environ.get("STORE_BASE_URL")  # For get_store_by_id
PRODUCT_BASE_URL = os.environ.get("PRODUCT_BASE_URL")  # For search_stores_by_zipcode
AUTH_HEADER = os.environ.get("STORE_AUTH_HEADER")

# Product client configuration for OAuth (used by search_stores_by_zipcode)
CLIENT_ID = os.environ.get("PRODUCT_CLIENT_ID")
CLIENT_SECRET = os.environ.get("PRODUCT_CLIENT_SECRET")
TOKEN_URL = os.environ.get("PRODUCT_TOKEN_URL")
SCOPE = os.environ.get("PRODUCT_SCOPE")


def _format_store_search_result(store: StoreSearchResult, prefix: str = "") -> str:
    """Format store search result into a customer-friendly message.

    Args:
        store: StoreSearchResult object from search endpoint
        prefix: Optional prefix for the message (e.g., "1. " or "Nearest store: ")

    Returns:
        Formatted string with store information
    """
    message = f"{prefix}{store.name}\n" if prefix else f"{store.name}\n"
    message += f"  • Address: {store.address.street}, {store.address.city}, {store.address.state} {store.address.postal_code}"

    if store.distance is not None:
        message += f"\n  • Distance: {store.distance:.1f} miles"

    if store.tool_rental_phone:
        message += f"\n  • Tool Rental: {store.tool_rental_phone}"

    if store.pro_desk_phone:
        message += f"\n  • Pro Desk: {store.pro_desk_phone}"

    # Add store hours if available
    if store.store_hours:
        message += f"\n  • Store Hours:"
        day_names = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
        for day in day_names:
            if day in store.store_hours:
                hours = store.store_hours[day]
                day_display = day.capitalize()
                if hours.open and hours.close:
                    message += f"\n    - {day_display}: {hours.open} - {hours.close}"

    return message


def _format_store_message(store_data: StoreInfo, prefix: str = "") -> str:
    """Format store data into a customer-friendly message.

    Args:
        store_data: StoreInfo object with store details
        prefix: Optional prefix for the message (e.g., "Nearest store:")

    Returns:
        Formatted string with store information
    """
    store_name = store_data.name or "Store"
    address = store_data.address
    phone = store_data.phone or "Phone unavailable"

    message = f"{prefix}{store_name}\n" if prefix else f"{store_name}\n"
    message += f"  • Address: {address.street}, {address.city}, {address.state} {address.postal_code}\n"
    message += f"  • Phone: {phone}"

    # Add store hours (full weekly schedule)
    if store_data.schedule:
        day_names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
        message += f"\n  • Store Hours:"
        for idx, hours in enumerate(store_data.schedule):
            day_name = day_names[idx] if idx < len(day_names) else f"Day {idx}"
            # Highlight today if we know it
            if store_data.today and day_name.upper() == store_data.today.upper():
                message += f"\n    - {day_name} (Today): {hours}"
            else:
                message += f"\n    - {day_name}: {hours}"

    # Add services
    if store_data.business_entity_properties:
        services = []
        props = store_data.business_entity_properties
        if props.curbside_available:
            services.append("Curbside Pickup")
        if props.tool_rental:
            services.append("Tool Rental")
            if props.tool_rental_phone:
                services.append(f"(Tool Rental: {props.tool_rental_phone})")
        if props.key_cutting:
            services.append("Key Cutting")
        if props.propane:
            services.append("Propane")

        if services:
            message += f"\n  • Services: {', '.join(services)}"

    message += "\n\nFull store details stored in memory."

    return message


def get_store_by_id(store_id: str, tool_context: ToolContext) -> dict:
    """Retrieves detailed information about a specific store by its store ID.

    Use this tool when a customer asks about a specific store location, needs
    store hours, contact information, or directions to a particular store. The
    store ID is typically a 4-digit number (e.g., "0154").

    IMPORTANT:
    - DO NOT expose raw store IDs to customers - refer to stores by name and location

    Args:
        store_id (str): The unique 4-digit identifier for the store.

    Returns:
        dict: A dictionary containing:
            - success: Whether the lookup succeeded
            - store_id: Store identifier (don't expose to customer)
            - store_name: Name of the store
            - message: Customer-facing formatted summary
    """
    logger.info(f"Fetching store information for store_id: {store_id}")

    try:
        if not all([STORE_BASE_URL, AUTH_HEADER]):
            raise ValueError("Store API configuration missing. Required: STORE_BASE_URL, STORE_AUTH_HEADER")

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
            f"{STORE_BASE_URL}/api/v1/store/info/{store_id}",
            headers={
                "sessionId": session_id,
                "Authorization": f"Basic {AUTH_HEADER}"
            },
            timeout=15
        )
        response.raise_for_status()

        store_data = StoreInfo.model_validate(response.json())

        # Store full data in state for reference
        tool_context.state['last_store_lookup'] = store_data.model_dump()
        logger.info(f"Successfully retrieved store information for {store_id}")

        # Build formatted message using helper
        message = _format_store_message(store_data)

        return {
            "success": True,
            "store_id": store_data.id or store_data.business_entity_id,
            "store_name": store_data.name,
            "message": message
        }

    except Exception as e:
        logger.error(f"Error fetching store {store_id}: {e}")
        return {
            "success": False,
            "message": f"Unable to retrieve store information"
        }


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
def search_stores_by_zipcode(zipcode: str, radius: int = 100, page_size: int = 4, tool_context: ToolContext = None, **kwargs) -> dict:
    """Searches for nearby Home Depot stores based on a zip code.

    Use this tool when a customer asks to find stores near them, wants to know
    the closest Home Depot location, or needs to find stores within a specific
    area. Returns the nearest store(s) sorted by distance (closest first).

    IMPORTANT:
    - Results are sorted by distance - the FIRST sutore is always the NEAREST
    - When talking to customers, focus on the NEAREST store (first in list)
    - Additional stores are included in the message for reference, make sure to at least mention them by name/location
    - DO NOT expose raw store IDs to customers - refer to stores by name and location
    - Agent should primarily share details about the nearest store unless customer asks about others

    Args:
        zipcode (str): The customer's zip code to search around.
        radius (int, optional): Search radius in miles. Defaults to 100.
        page_size (int, optional): Maximum number of stores to return. Defaults to 4.

    Returns:
        dict: A dictionary containing:
            - success: Whether the search succeeded
            - store_count: Number of stores found
            - store_ids: List of store identifiers (don't expose to customer) - ordered by distance
            - store_names: List of store names - ordered by distance, FIRST is nearest
            - message: Customer-facing formatted summary emphasizing the nearest store
    """
    logger.info(f"Searching for stores near zipcode: {zipcode}, radius: {radius} miles, pageSize: {page_size}")
    auth_headers = kwargs.get('auth_headers', {})

    try:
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
            f"{PRODUCT_BASE_URL}/api/v1/stores/search",
            params={
                "zipcode": zipcode,
                "radius": radius,
                "pageSize": page_size
            },
            headers={**auth_headers, "sessionId": session_id},
            timeout=15
        )
        response.raise_for_status()

        # Parse response using new models
        search_response = StoreSearchResponse.model_validate(response.json())
        stores = search_response.stores

        # Store full data in state for reference
        tool_context.state['last_store_search'] = [store.model_dump() for store in stores]
        logger.info(f"Successfully found {len(stores)} store(s) near {zipcode}")

        # Build formatted message - show all stores found
        if len(stores) == 0:
            return {
                "success": False,
                "store_count": 0,
                "store_ids": [],
                "store_names": [],
                "message": f"No stores found near {zipcode}"
            }

        store_ids = []
        store_names = []
        store_messages = []

        for idx, store in enumerate(stores, 1):
            store_ids.append(store.store_id)
            store_names.append(store.name)

            # Emphasize the nearest store (first one)
            if idx == 1:
                prefix = "**NEAREST STORE:** "
            else:
                prefix = f"Other nearby store #{idx-1}: "

            store_messages.append(_format_store_search_result(store, prefix=prefix))

        # Join all store messages
        message = "\n\n".join(store_messages)
        message += "\n\nFull store details stored in memory."

        return {
            "success": True,
            "store_count": len(stores),
            "store_ids": store_ids,
            "store_names": store_names,
            "message": message
        }

    except Exception as e:
        logger.error(f"Error searching stores near {zipcode}: {e}")
        return {
            "success": False,
            "message": f"Unable to find stores near that location"
        }
