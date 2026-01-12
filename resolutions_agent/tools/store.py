import os
import logging
import requests
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from google.adk.tools import ToolContext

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
BASE_URL = os.environ.get("STORE_BASE_URL")
AUTH_HEADER = os.environ.get("STORE_AUTH_HEADER")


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

    Raises:
        requests.HTTPError: If API request fails
        ValidationError: If response validation fails
    """
    logger.info(f"Fetching store information for store_id: {store_id}")

    if not all([BASE_URL, AUTH_HEADER]):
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

    try:
        response = requests.get(
            f"{BASE_URL}/api/v1/store/info/{store_id}",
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


def search_stores_by_zipcode(zipcode: str, radius: int = 100, fetch_count: int = 3, tool_context: ToolContext = None) -> dict:
    """Searches for nearby Home Depot stores based on a zip code.

    Use this tool when a customer asks to find stores near them, wants to know
    the closest Home Depot location, or needs to find stores within a specific
    area. Returns the nearest store(s) based on the queried zip code.

    IMPORTANT:
    - DO NOT expose raw store IDs to customers - refer to stores by name and location

    Args:
        zipcode (str): The customer's zip code to search around.
        radius (int, optional): Search radius in miles. Defaults to 100.
        fetch_count (int, optional): Maximum number of stores to return. Defaults to 3.

    Returns:
        dict: A dictionary containing:
            - success: Whether the search succeeded
            - store_count: Number of stores found
            - store_ids: List of store identifiers (don't expose to customer)
            - store_names: List of store names
            - message: Customer-facing formatted summary

    Raises:
        requests.HTTPError: If API request fails
        ValidationError: If response validation fails
    """
    logger.info(f"Searching for stores near zipcode: {zipcode}, radius: {radius} miles, limit: {fetch_count}")

    if not all([BASE_URL, AUTH_HEADER]):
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

    try:
        response = requests.get(
            f"{BASE_URL}/api/v1/store/info",
            params={
                "zipCode": zipcode,
                "radius": radius,
                "fetchCount": fetch_count
            },
            headers={
                "sessionId": session_id,
                "Authorization": f"Basic {AUTH_HEADER}"
            },
            timeout=15
        )
        response.raise_for_status()

        response_data = response.json()

        # Defensive handling: API may return single object or array (schema mismatch)
        if isinstance(response_data, dict):
            # Single store object (current API behavior)
            store_data = StoreInfo.model_validate(response_data)
            stores = [store_data]
        elif isinstance(response_data, list):
            # Array of stores (documented schema behavior)
            stores = [StoreInfo.model_validate(store) for store in response_data]
        else:
            # Unexpected format
            raise ValueError(f"Unexpected response format: {type(response_data)}")

        # Store full data in state for reference
        tool_context.state['last_store_search'] = [store.model_dump() for store in stores]
        logger.info(f"Successfully found {len(stores)} store(s) near {zipcode}")

        # Build formatted message - show all stores found
        if len(stores) == 1:
            message = _format_store_message(stores[0], prefix="Nearest store: ")
            store_ids = [stores[0].id or stores[0].business_entity_id]
            store_names = [stores[0].name]
        else:
            # Multiple stores found - list them all
            message = f"Found {len(stores)} stores near {zipcode}:\n\n"
            store_ids = []
            store_names = []
            for idx, store in enumerate(stores, 1):
                store_message = _format_store_message(store, prefix=f"{idx}. ")
                message += store_message
                store_ids.append(store.id or store.business_entity_id)
                store_names.append(store.name)
                if idx < len(stores):
                    message += "\n\n"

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
