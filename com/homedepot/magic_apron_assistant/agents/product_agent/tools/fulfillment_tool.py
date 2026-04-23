import json
import logging
from google.adk.tools import ToolContext, FunctionTool
import asyncio
from typing import Optional

from pydantic import BaseModel, Field
from datetime import datetime, timedelta
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.agents.product_agent.utils import GenericUtils
from com.homedepot.magic_apron_assistant.agents.product_agent.utils.MarkdownFormatUtils import (
    format_rec_catalog,
    json_response_to_markdown,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import (
    DataFormatUtils,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import (
    RehubConfigOrchestrator,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import (
    AsyncHttpClient,
)
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import (
    FULFILMENT_QUERY,
    APPLIANCE_FULFILMENT,
)
from com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgentPrompts import (
    GENERAL_FULFILMENT_PROMPT,
    APPLIANCE_FULFILMENT_PROMPT,
    OOS_RECS_PROMPT,
    OOS_RECS_EMPTY_PROMPT,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import (
    ConfigurationManagerUtils,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.VantageTokenManager import (
    VantageTokenManager,
)
from com.homedepot.magic_apron_assistant.processors.RecommendationDataProcessor import (
    RecommendationDataProcessor,
)

logger = logging.getLogger(__name__)
headers = {"x-experience-name": "graphqlApi"}
url = "https://www.edge-pr.homedepot.com/federation-gateway/graphql"


async def get_fulfillment_and_aisle_and_bay_info(
    tool_context: ToolContext, store_zip: str, store_id: str, item_id: str
) -> str:
    """
    Retrieves fulfillment information for a product, including instore location, in stock status, in-store aisle/bay location, shipping, delivery, and pickup options.

    Args:
        store_zip (str): The ZIP code of the store or user location.
        store_id (str): The ID of the store to check fulfillment options.
        item_id (str): The product item ID to retrieve fulfillment information for.

    Returns:
        str: A JSON-formatted string containing fulfillment details and availability information.

    Example:
        >>> get_fulfillment_and_aisle_and_bay_info(store_zip="30301", store_id="1234", item_id="567890")
    """
    try:
        product_query_enabled, ffa_enabled, bodfs_enabled = await asyncio.gather(
            RehubConfigOrchestrator.is_feature_switch_enabled(
                FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED
            ),
            RehubConfigOrchestrator.is_feature_switch_enabled_default_false(
                FeatureSwitch.FFA_FULFILLMENT_ENABLED
            ),
            RehubConfigOrchestrator.is_feature_switch_enabled_default_false(
                FeatureSwitch.BODFS_DELIVERY_SLOTS_ENABLED
            ),
        )

        tool_context.state["intent"].append(Constants.INTENT_FULFILMENT)

        if not product_query_enabled:
            logger.warning(
                "[get_fulfillment_and_aisle_and_bay_info] Fulfillment query is disabled"
            )
            return json.dumps({"error": "Fulfillment query is disabled"}, indent=2)

        # Log the request
        logger.info(
            f"[get_fulfillment_and_aisle_and_bay_info] Fetching fulfillment details for OMS_ID: {item_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}"
        )

        # Normalize inputs to string format
        item_id, store_id, zip_code = str(item_id), str(store_id), str(store_zip)

        # Check if product is an appliance and route accordingly
        major_appliance_info = await GenericUtils.is_major_appliance(item_id)
        if major_appliance_info:
            (
                appliance_flag,
                product_label,
                store_sku,
                model_number,
                special_order_sku,
                oms_thd_sku,
            ) = major_appliance_info
            logger.info(
                f"Fetching fulfillment details for OMS_ID: {item_id}, Store_ID: {store_id}, Store_ZIP: {store_zip}, store_sku: {store_sku} with appliance_flag: {appliance_flag}, oms_thd_sku: {oms_thd_sku}"
            )
        else:
            logger.info(
                f"Item discontinued or error fetching product details for item_id: {item_id}"
            )
            return GENERAL_FULFILMENT_PROMPT + str({"Item not found"})

        try:
            if ffa_enabled:
                logger.info("FFA fulfillment is enabled, using FFA methods")
                if appliance_flag:
                    return await process_appliance_fulfillment_ffa(
                        tool_context,
                        store_id,
                        item_id,
                        zip_code,
                        store_sku,
                        model_number,
                        special_order_sku,
                        bodfs_enabled,
                    )
                else:
                    return await process_regular_ffa_fulfillment(
                        tool_context,
                        store_id,
                        item_id,
                        zip_code,
                        store_sku,
                        bodfs_enabled,
                    )
            else:
                logger.info(
                    "FFA fulfillment is disabled, using original fulfillment methods"
                )
                if appliance_flag:
                    return await process_appliance_fulfillment(
                        tool_context, item_id, store_id, zip_code, store_sku, flag=True
                    )
                else:
                    return await process_regular_fulfillment(
                        tool_context, item_id, store_id, zip_code, store_sku
                    )

        except json.JSONDecodeError:
            logger.error(
                f"Error in Product Agent Tool: get_fulfillment_and_aisle_and_bay_info Error: Invalid JSON response from API",
                exc_info=True,
            )
            return {"error": "Invalid JSON response from fulfillment tool API"}
        except Exception as e:
            logger.error(
                f"Error in Product Agent Tool: get_fulfillment_and_aisle_and_bay_info fetching product fulfillment details. Error: {str(e)}",
                exc_info=True,
            )
            return {"error": "Failed to retrieve product fulfillment details"}
    except Exception as e:
        logger.error(
            f"Error in Product Agent Tool: get_fulfillment_and_aisle_and_bay_info: {str(e)}",
            exc_info=True,
        )
        return {"error": "An unexpected error occurred"}


async def process_appliance_fulfillment_ffa(
    tool_context: ToolContext,
    store_id: str,
    item_id: str,
    zip_code: str,
    store_sku: str,
    model_number: str,
    special_order_sku: str,
    bodfs_enabled: bool,
):
    """Process fulfillment for appliance products using FFA."""

    # Fetch vendor info
    logger.info(
        f"Fetching vendor info for appliance SKU: {store_sku}, SO SKU: {special_order_sku}, Store: {store_id}"
    )

    # Initialize vendor vars before try so they are always bound if the API call raises
    m_vendor_channel_2 = None  # Special order
    m_vendor_channel_5 = None  # Online
    m_vendor_channel_1 = None  # In-store
    m_vendor = None

    # Get vendor info from BigTable via RAPPER API call
    try:
        vendor_info_rapper_call = await get_ma_ffa_vendor_rapper_api_call(
            product_id=item_id,
            store_sku=store_sku,
            special_order_sku=special_order_sku,
            store_id=store_id,
        )
        # Handle BigTable vendor info
        if vendor_info_rapper_call and not isinstance(
            vendor_info_rapper_call, Exception
        ):
            m_vendor_channel_2 = vendor_info_rapper_call.get("channel_2_vendor")
            m_vendor_channel_5 = vendor_info_rapper_call.get("channel_5_vendor")
            m_vendor_channel_1 = vendor_info_rapper_call.get("channel_1_vendor")
            logger.info(
                f"BigTable vendors - Channel 2: {m_vendor_channel_2}, Channel 5: {m_vendor_channel_5}, Channel 1: {m_vendor_channel_1}"
            )
        else:
            logger.warning(
                f"Failed to fetch BigTable vendor info: {vendor_info_rapper_call if isinstance(vendor_info_rapper_call, Exception) else 'No data'}"
            )

        # Determine vendor to use: Priority is channel 2 (special order), then channel 5 (online), then channel 1 (in-store)
        m_vendor = m_vendor_channel_2 or m_vendor_channel_5 or m_vendor_channel_1

        if m_vendor_channel_2:
            logger.info(
                f"Using mVendor from channel 2 (special order): {m_vendor_channel_2}"
            )
        elif m_vendor_channel_5:
            logger.info(f"Using mVendor from channel 5 (online): {m_vendor_channel_5}")
        else:
            logger.warning(
                f"No active vendor found for appliance SKU: {store_sku}, proceeding without mVendor"
            )
    except Exception as e:
        logger.warning(
            f"No active vendor found for appliance SKU: {store_sku}, proceeding without mVendor"
        )

    # Construct variables for the FFA fulfillment query
    ffa_appliance_payload = {
        "sellingLocation": store_id,
        "items": [
            {
                "productId": item_id,
                "modelNo": model_number,
                "lineId": "01",
                "quantity": 1,
                "mVendor": m_vendor,
                "subscriptionAvailable": False,
                "deliveryZipCode": zip_code,
            }
        ],
    }

    aisle_bay_vars = {"itemIds": item_id, "localStoreId": store_id, "zipCode": zip_code}

    response_data = await GenericUtils.get_ffa_fulfillment(
        ffa_appliance_payload, standard_fulfillment_flag=False
    )

    if response_data:
        response_data = await extract_best_fulfillment_info_ffa_appliances(
            response_data, ffa_appliance_payload, bodfs_enabled
        )

        # Add vendor information to response
        response_data["vendor_info"] = {
            "special_order_vendor": m_vendor_channel_2,  # Channel 2
            "in_store_vendor": m_vendor_channel_1,
            "online_vendor": m_vendor_channel_5,
            "vendor_used": m_vendor,
        }

        # Extract instore location data
        instore_location_data = await GenericUtils.get_aisle_bay_info(
            store_id, store_sku
        )

        # extract all invLocDesc values
        try:
            if instore_location_data and isinstance(instore_location_data, dict):
                inv_loc_descs = [
                    sku.get("aisleBayInfo", {}).get("invLocDesc")
                    for sku in instore_location_data.get("storeSkus", [])
                    if sku.get("aisleBayInfo", {}).get("invLocDesc")
                ]
            else:
                inv_loc_descs = ""
        except Exception as e:
            logger.error(f"Error extracting invLocDesc: {e}")
            inv_loc_descs = ""

        response_data["aisle_bay_location"] = inv_loc_descs
        response_data["Today_is"] = str(datetime.now().date())

        oos_enabled = await RehubConfigOrchestrator.is_feature_switch_enabled(
            FeatureSwitch.OOS_ENABLED
        )

        elegibility = response_data.get("eligibility", {})

        if (
            (elegibility.get("max_scheduled_availability") or 0) <= 0
            and (elegibility.get("max_ship_to_store_availability") or 0) <= 0
            and (elegibility.get("max_pickup_availability") or 0) <= 0
            and (elegibility.get("max_unscheduled_availability") or 0) <= 0
            and oos_enabled
        ):
            logger.info("Finding recommendations for OOS appliance item")
            recommendations = await out_of_stock_handling(item_id, store_id, zip_code)

            if not recommendations.get("Product Recommendation Data", None):
                logger.info("No product recommendations found for OOS appliance item")
                return OOS_RECS_EMPTY_PROMPT

            tool_context.state["search_results"] = recommendations

            return OOS_RECS_PROMPT + "\n" + json.dumps(recommendations, indent=2)

    else:
        response_data = {}

    markdown_json = json_response_to_markdown(response_data, max_rows=50, max_cols=20)
    if markdown_json:
        context_data = markdown_json
    else:
        context_data = json.dumps(response_data, indent=2)
    return GENERAL_FULFILMENT_PROMPT + "\n" + context_data


async def process_regular_ffa_fulfillment(
    tool_context: ToolContext,
    store_id: str,
    item_id: str,
    zip_code: str,
    store_sku: str,
    bodfs_enabled: bool,
):
    """Process fulfillment for regular (non-appliance) products using FFA."""
    ffa_standard_ful_payload = {
        "sellingLocation": "8119",
        "items": [
            {
                "lineId": "01",
                "sku": store_sku,
                "productId": item_id,
                "quantity": "1",
                "localStore": store_id,
                "deliveryZipCode": zip_code,
            }
        ],
    }
    aisle_bay_vars = {
        "itemId": item_id,
        "storeId": store_id,
        "zipCode": zip_code,
    }

    response_data = await GenericUtils.get_ffa_fulfillment(
        ffa_standard_ful_payload, standard_fulfillment_flag=True
    )

    if response_data:
        processed_data = await extract_best_fulfillment_info_ffa_standard(
            response_data, ffa_standard_ful_payload, bodfs_enabled
        )
        # Extract instore location data
        instore_location_data = await GenericUtils.get_aisle_bay_info(
            store_id, store_sku
        )

        processed_data["Today_is"] = str(datetime.now().date())

        oos_enabled = await RehubConfigOrchestrator.is_feature_switch_enabled(
            FeatureSwitch.OOS_ENABLED
        )

        elegibility = processed_data.get("default_options", {})

        if (
            all(
                item.get("availability_status") == "UNAVAILABLE" for item in elegibility
            )
            and oos_enabled
        ):
            logger.info("Finding recommendations for OOS regular item")
            recommendations = await out_of_stock_handling(item_id, store_id, zip_code)

            if not recommendations.get("Product Recommendation Data", None):
                logger.info("No product recommendations found for OOS regular item")
                return OOS_RECS_EMPTY_PROMPT

            tool_context.state["search_results"] = recommendations

            return OOS_RECS_PROMPT + "\n" + json.dumps(recommendations, indent=2)

        pickup_availability = False
        for item in elegibility:
            if item.get("buy_online_pickup_in_store") is True:
                pickup_availability = item.get("delivery_location", {}).get(
                    "is_available_pickup_option", False
                )
                break

        if not pickup_availability:
            processed_data["aisle_bay_location"] = (
                "Aisle bay location is not available for this product."
            )
        else:
            # extract all invLocDesc values
            try:
                if instore_location_data and isinstance(instore_location_data, dict):
                    inv_loc_descs = [
                        sku.get("aisleBayInfo", {}).get("invLocDesc")
                        for sku in instore_location_data.get("storeSkus", [])
                        if sku.get("aisleBayInfo", {}).get("invLocDesc")
                    ]
                else:
                    inv_loc_descs = ""
            except Exception as e:
                logger.error(f"Error extracting invLocDesc: {e}")
                inv_loc_descs = ""

            processed_data["aisle_bay_location"] = inv_loc_descs

    else:
        processed_data = {}

    markdown_json = json_response_to_markdown(processed_data, max_rows=50, max_cols=20)
    if markdown_json:
        context_data = markdown_json
    else:
        context_data = json.dumps(processed_data, indent=2)
    return GENERAL_FULFILMENT_PROMPT + "\n" + context_data


async def process_appliance_fulfillment(
    tool_context: ToolContext,
    oms_id: str,
    store_id: str,
    store_zip: str,
    store_sku: str,
    flag: bool,
) -> str:
    """Process fulfillment for appliance products."""
    appliance_fulfillment_var = {
        "itemIds": oms_id,
        "localStoreId": store_id,
        "zipCode": store_zip,
    }

    # Make the async API call to retrieve appliance fulfillment details
    api_result = await AsyncHttpClient.fetch_data(
        url=ConfigurationManagerUtils.get_service_url(
            service_name="appliance-fulfilment"
        ),
        payload={"query": APPLIANCE_FULFILMENT, "variables": appliance_fulfillment_var},
        headers=headers,
    )

    # Extract and process JSON response
    response_data = api_result.json()
    response_data = await extract_best_fulfillment_info(response_data)

    # Extract instore location data
    instore_location_data = await GenericUtils.get_aisle_bay_info(store_id, store_sku)

    # extract all invLocDesc values
    if instore_location_data and isinstance(instore_location_data, dict):
        inv_loc_descs = [
            sku.get("aisleBayInfo", {}).get("invLocDesc")
            for sku in instore_location_data.get("storeSkus", [])
            if sku.get("aisleBayInfo", {}).get("invLocDesc")
        ]
    else:
        inv_loc_descs = None

    response_data["aisle_bay_location"] = inv_loc_descs

    oos_enabled = await RehubConfigOrchestrator.is_feature_switch_enabled(
        FeatureSwitch.OOS_ENABLED
    )
    if response_data.get("fulfillment_type") is None and oos_enabled:
        logger.info("Finding recommendations for OOS appliance item")
        recommendations = await out_of_stock_handling(oms_id, store_id, store_zip)

        if not recommendations.get("Product Recommendation Data", None):
            logger.info("No product recommendations found for OOS appliance item")
            return OOS_RECS_EMPTY_PROMPT

        # Mirror get_product_search behavior: save recs for downstream formatting
        rec_table = recommendations.get("Product Recommendation Data")
        if rec_table:
            tool_context.state["search_results"] = rec_table

        logger.info(
            f"[get_fulfillment_and_aisle_and_bay_info] Recommendations under fulfillment response : {json.dumps(recommendations)}"
        )
        return OOS_RECS_PROMPT + "\n" + json.dumps(recommendations, indent=2)

    logger.info(
        f"[get_fulfillment_and_aisle_and_bay_info] Appliance Fulfillment Response: {json.dumps(response_data)}"
    )
    # Format response with prompt for better context
    return APPLIANCE_FULFILMENT_PROMPT + "\n" + json.dumps(response_data, indent=2)


async def process_regular_fulfillment(
    tool_context: ToolContext,
    oms_id: str,
    store_id: str,
    store_zip: str,
    store_sku: str,
) -> str:

    # TODO ***************** Extract this block into a function *****************
    """Process fulfillment for regular (non-appliance) products."""
    fulfillment_vars = {
        "itemId": oms_id,
        "storeId": store_id,
        "zipCode": store_zip,
    }

    # Make the async API call to retrieve fulfillment details
    api_result = await AsyncHttpClient.fetch_data(
        url=url,
        payload={"query": FULFILMENT_QUERY, "variables": fulfillment_vars},
        headers=headers,
    )

    # Extract JSON response
    response_data = api_result.json()

    # Validate response data
    if not response_data or "data" not in response_data:
        logger.error(
            f"[get_fulfillment_and_aisle_and_bay_info] Invalid fulfillment response: {response_data}"
        )
        return json.dumps({"error": "Invalid fulfillment data"}, indent=2)

    # ***************** end block *****************

    # Extract instore location data
    instore_location_data = await GenericUtils.get_aisle_bay_info(store_id, store_sku)

    # Extract fulfillment options
    fulfillment_options = DataFormatUtils.safe_get(
        response_data, ["data", "product", "fulfillment", "fulfillmentOptions"], []
    )

    # Extract and format fulfillment details
    processed_data = await DataFormatUtils.extract_fulfillment_details(
        instore_location_data, fulfillment_options
    )

    logger.info(
        f"[get_fulfillment_and_aisle_and_bay_info] Regular Fulfillment Response: {json.dumps(processed_data)}"
    )

    afs = processed_data.get("available_fulfillment_services", {})
    oos_enabled = await RehubConfigOrchestrator.is_feature_switch_enabled(
        FeatureSwitch.OOS_ENABLED
    )
    if (
        not afs or not (afs.get("delivery_services") or afs.get("pickup_services"))
    ) and oos_enabled:
        recommendations = await out_of_stock_handling(oms_id, store_id, store_zip)

        if not recommendations.get("Product Recommendation Data", None):
            return OOS_RECS_EMPTY_PROMPT

        # Mirror get_product_search behavior: save recs for downstream formatting
        rec_table = recommendations.get("Product Recommendation Data")
        if rec_table:
            tool_context.state["search_results"] = rec_table

        logger.info(
            f"[get_fulfillment_and_aisle_and_bay_info] Recommendations under fulfillment response : {json.dumps(recommendations)}"
        )
        return OOS_RECS_PROMPT + "\n" + json.dumps(recommendations, indent=2)

    return GENERAL_FULFILMENT_PROMPT + "\n" + json.dumps(processed_data, indent=2)


async def extract_best_fulfillment_info_ffa_appliances(
    payload: dict, ffa_appliance_payload: dict, bodfs_enabled: bool
) -> dict:
    """
    Extracts the best fulfillment information from FFA fulfillment payload.
    Args:
        payload (dict): The original fulfillment response payload.
        ffa_appliance_payload: dict: The variables used for the FFA fulfillment query, needed for fetching delivery time slots for bodfs fulfillment type.
        bodfs_enabled: bool: Flag to check if BODFS delivery slots feature is enabled.
    Returns:
        dict: A comprehensive dictionary with fulfillment information including:
              - Delivery dates and availability
              - Delivery costs and charges
              - Pickup eligibility
              - Shipping restrictions
    """
    try:
        fulfillment_options = payload.get("fulfillmentOptions", [])
        items = payload.get("items", [])

        # Initialize result with default values
        result = {
            "availability_status": "UNAVAILABLE",
            "fulfillment_type": None,
            "earliest_delivery_date": None,
            "delivery_dates": {},
            "delivery_cost": {},
            "inventory": {},
            "eligibility": {},
            "shipping_restrictions": {},
            "delivery_slots": [],
            "delivery_location": {},
            "warnings": [],
        }
        # Check for hidden or discontinued item
        if any(
            "hide item is true" in err.get("message", "")
            for err in payload.get("errors", [])
        ):
            logger.warning(f"Item is hidden or discontinued. Skipping FFA logic.")
            return {"availability_status": "ITEM NOT AVAILABLE"}

        # Extract item-level information
        if items:
            item = items[0]

            # Eligibility information
            result["eligibility"] = {
                "scheduled_delivery": item.get("scheduledEligible", False),
                "unscheduled_delivery": item.get("unscheduledEligible", False),
                "pickup_eligible": item.get("pickupEligible", False),
                "ship_to_store_eligible": item.get("shipToStoreEligible", False),
                "max_scheduled_availability": item.get("maxScheduledAvailability", 0),
                "max_unscheduled_availability": item.get(
                    "maxUnscheduledAvailability", 0
                ),
                "max_pickup_availability": item.get("maxPickupAvailability", 0),
                "max_ship_to_store_availability": item.get(
                    "maxShipToStoreAvailability", 0
                ),
            }

            # Shipping restrictions
            result["shipping_restrictions"] = {
                "excluded_states": item.get("excludedShipStates", []),
                "boss_allowable_states": item.get("bossAllowableStates", []),
            }
            # Dimensions (useful for delivery planning)
            dimensions = item.get("dimensions", {})
            if dimensions:
                result["dimensions"] = {
                    "depth": dimensions.get("packagedDepth", {}),
                    "height": dimensions.get("packagedHeight", {}),
                    "width": dimensions.get("packagedWidth", {}),
                    "weight": dimensions.get("packagedGrossWeight", {}),
                }

        # Process fulfillment options
        if not fulfillment_options:
            logger.warning("No fulfillment options found for appliance in FFA response")
            return result

        # Find the default or first delivery option
        default_option = None
        for option in fulfillment_options:
            if (
                option.get("defaultFulfillmentOption")
                and option.get("fulfillmentType", {}).get("carrierMethod") == "DA"
            ):
                default_option = option
                break

        if not default_option and fulfillment_options:
            # Fallback to first option with services
            for option in fulfillment_options:
                if option.get("services"):
                    default_option = option
                    break

        if not default_option:
            logger.warning("No valid fulfillment option with services found")
            return result

        # Extract fulfillment type
        fulfillment_type_info = default_option.get("fulfillmentType", {})
        result["fulfillment_type"] = fulfillment_type_info.get("customerSelection")
        result["carrier_method"] = fulfillment_type_info.get("carrierMethod")

        if (
            result["fulfillment_type"] == "delivery"
            and result["carrier_method"] == "DA"
        ):
            result["ful_type"] = "bodfs"
            result["ful_type_descp"] = "Deliver from store"
            if bodfs_enabled:
                logger.info(
                    "Bodfs fulfillment type identified and flag enabled, fetching delivery time slots"
                )
                try:
                    # Getting time slots for delivery
                    time_slots = await get_time_slots_bodfs(ffa_appliance_payload)
                    result["delivery_windows"] = time_slots
                except Exception as e:
                    logger.warning(
                        f"Error fetching delivery time windows: {e}", exc_info=True
                    )
                    result["delivery_windows"] = []
        elif (
            result["fulfillment_type"] == "delivery"
            and result["carrier_method"] == "shipped"
        ):
            result["ful_type"] = "sth"
            result["ful_type_descp"] = "ship to home"
        else:
            result["ful_type"] = None
            result["ful_type_descp"] = None

        # Extract location/inventory information
        locations = default_option.get("locations", [])
        if locations:
            location = locations[0]
            result["delivery_location"]["location_type"] = location.get("locationType")

            inventory_data = location.get("inventory", [])
            if inventory_data:
                inv = inventory_data[0]
                result["inventory"] = {
                    "available_quantity": inv.get("availableQty", 0),
                    "earliest_delivery_date": inv.get("earliestDeliveryDate"),
                }
                result["earliest_delivery_date"] = inv.get("earliestDeliveryDate")

                # Update availability status based on inventory
                if inv.get("availableQty", 0) > 0:
                    result["availability_status"] = "AVAILABLE"

        # Extract service information (delivery details)
        services = default_option.get("services", [])
        if services:
            service = services[0]

            # Service description
            result["service_description"] = {
                "code": service.get("serviceCode"),
                "description": service.get("serviceDescription"),
            }

            # Delivery costs
            result["delivery_cost"] = {
                "total_charge": service.get("discountedTotalCharge", 0.0),
            }

            # Delivery dates
            date_info = service.get("date", {})
            result["delivery_dates"] = {
                "is_scheduled": date_info.get("isDateScheduled", False),
                "start_date": date_info.get("startDate"),
            }

        # Update availability status based on eligibility
        if items and items[0].get("scheduledEligible", False):
            result["availability_status"] = "AVAILABLE"
        return result

    except Exception as e:
        logger.error(
            f"Error extracting fulfillment info from FFA payload: {e}", exc_info=True
        )
        return {
            "availability_status": "ERROR",
            "fulfillment_type": None,
            "earliest_delivery_date": None,
        }


async def extract_best_fulfillment_info_ffa_standard(
    payload: dict, ffa_standard_ful_payload: dict, bodfs_enable: bool
) -> dict:
    """
    Extracts the best fulfillment information from FFA fulfillment payload.
    Args:
        payload (dict): The original fulfillment response payload.
        ffa_standard_ful_payload : dict: The variables used for the FFA fulfillment query, needed for fetching delivery time slots for bodfs fulfillment type.
        bodfs_enable: bool: Flag to check if BODFS delivery slots feature is enabled.
    Returns:
        dict: A comprehensive dictionary with fulfillment information including:
              - Delivery dates and availability
              - Delivery costs and charges
              - Pickup eligibility
              - Shipping restrictions
    """
    try:
        fulfillment_options = payload.get("fulfillmentOptions", [])
        items = payload.get("items", [])

        # Initialize result with default values
        base_info = {"eligibility": {}, "shipping_restrictions": {}, "dimensions": {}}

        # Extract item-level information
        if items:
            item = items[0]

            # Eligibility information
            base_info["eligibility"] = {
                "scheduled_delivery": item.get("scheduledEligible", False),
                "unscheduled_delivery": item.get("unscheduledEligible", False),
                "pickup_eligible": item.get("pickupEligible", False),
                "ship_to_store_eligible": item.get("shipToStoreEligible", False),
                "max_scheduled_availability": item.get("maxScheduledAvailability", 0),
                "max_unscheduled_availability": item.get(
                    "maxUnscheduledAvailability", 0
                ),
                "max_pickup_availability": item.get("maxPickupAvailability", 0),
                "max_ship_to_store_availability": item.get(
                    "maxShipToStoreAvailability", 0
                ),
            }
            if item.get("maxPickupInStoreAvailability") is not None:
                base_info["eligibility"]["maxPickupInStoreAvailability"] = item.get(
                    "maxPickupInStoreAvailability", 0
                )

            # Shipping restrictions
            base_info["shipping_restrictions"] = {
                "excluded_states": item.get("excludedShipStates", []),
                "boss_allowable_states": item.get("bossAllowableStates", []),
            }
            # Dimensions (useful for delivery planning)
            dimensions = item.get("dimensions", {})
            if dimensions:
                base_info["dimensions"] = {
                    "depth": dimensions.get("packagedDepth", {}),
                    "height": dimensions.get("packagedHeight", {}),
                    "width": dimensions.get("packagedWidth", {}),
                    "weight": dimensions.get("packagedGrossWeight", {}),
                }

        # Process fulfillment options
        if not fulfillment_options:
            logger.warning("No fulfillment options found for appliance in FFA response")
            return base_info

        # Find the default or first delivery option
        da_options = [
            option
            for option in fulfillment_options
            if option.get("defaultFulfillmentOption", {}) == True
        ]

        if not da_options and fulfillment_options:
            # Fallback to first option with services
            for option in fulfillment_options:
                if option.get("services"):
                    da_options = option
                    break

        if not da_options:
            logger.warning("No valid fulfillment option with services found")
            return base_info

        results = []
        for option in da_options:
            fulfillment_type_info = option.get("fulfillmentType", {})
            result = {
                "availability_status": "UNAVAILABLE",
                "fulfillment_type": fulfillment_type_info.get("customerSelection"),
                "carrier_method": fulfillment_type_info.get("carrierMethod"),
                "delivery_dates": {},
                "delivery_cost": {},
                "inventory": {},
                "delivery_location": {},
                "fulfillment_address": {},
                "service_description": {},
                "warnings": [],
            }
            if (
                result["fulfillment_type"] == "delivery"
                and result["carrier_method"] == "DA"
            ):
                result["ful_type"] = "bodfs"
                result["ful_type_descp"] = "Deliver from store"
                if bodfs_enable:
                    logger.info(
                        "Bodfs fulfillment type identified and flag enabled, fetching delivery time slots"
                    )
                    try:
                        # Getting time slots for delivery
                        time_slots = await get_time_slots_bodfs(
                            ffa_standard_ful_payload
                        )
                        result["delivery_windows"] = time_slots
                    except Exception as e:
                        logger.error(
                            f"Error fetching delivery time windows: {e}", exc_info=True
                        )
                        result["delivery_windows"] = []
            elif (
                result["fulfillment_type"] == "delivery"
                and result["carrier_method"] == "shipped"
            ):
                result["ful_type"] = "sth"
                result["ful_type_descp"] = "ship to home"
            elif (
                result["fulfillment_type"] == "pickup"
                and result["carrier_method"] == "shipped"
            ):
                result["ful_type"] = "boss"
                result["ful_type_descp"] = "Ship to store for pickup"
            elif (
                result["fulfillment_type"] == "pickup"
                and result["carrier_method"] == "NA"
            ):
                result["ful_type"] = "bopis"
                result["ful_type_descp"] = "In-store pickup"
            else:
                result["ful_type"] = None
                result["ful_type_descp"] = None

            if (
                fulfillment_type_info.get("customerSelection") == "pickup"
                and fulfillment_type_info.get("carrierMethod") == "NA"
            ):
                for loc in option.get("locations", []):
                    if loc.get("bopisFlag") is True:
                        result["buy_online_pickup_in_store"] = True
                    else:
                        result["buy_online_pickup_in_store"] = False
                        break

            locations = option.get("locations", [])

            if locations:
                location = locations[0]
                result["delivery_location"]["location_type"] = location.get(
                    "locationType"
                )
                inventory_data = location.get("inventory", [])
                if result["ful_type"] == "bopis":
                    bopis_flag = location.get("bopisFlag", False)
                    result["delivery_location"][
                        "buy_online_pickup_in_store"
                    ] = bopis_flag
                    isAvailablePickupOption = location.get(
                        "isAvailablePickupOption", False
                    )
                    result["delivery_location"][
                        "is_available_pickup_option"
                    ] = isAvailablePickupOption

                if inventory_data:
                    inv = inventory_data[0]
                    result["inventory"] = {
                        "available_quantity": inv.get("availableQty", 0),
                    }
                    if inv.get("availableQty", 0) > 0:
                        result["availability_status"] = "AVAILABLE"

            services = option.get("services", [])
            if services:
                service = services[0]
                result["service_description"] = {
                    "code": service.get("serviceCode"),
                    "description": service.get("serviceDescription"),
                }
                result["delivery_cost"] = {
                    "total_charge": service.get("discountedTotalCharge", 0.0),
                }
                date_info = service.get("date", {})
                result["delivery_dates"] = {
                    "is_scheduled": date_info.get("isDateScheduled", False),
                    "start_date": date_info.get("startDate"),
                }

            fulfillment_address = option.get("fulfillmentAddress", {})
            if fulfillment_address:
                result["fulfillment_address"] = fulfillment_address

            results.append(result)

        final_result = {"product_info": base_info, "default_options": results}
        return final_result

    except Exception as e:
        logger.error(
            f"Error extracting fulfillment info from FFA payload: {e}", exc_info=True
        )
        return {
            "availability_status": "ERROR",
            "fulfillment_type": None,
            "earliest_delivery_date": None,
        }


async def extract_best_fulfillment_info(payload: dict) -> dict:
    """
    Extracts the best fulfillment information from Home Depot fulfillment payload.
    Args:
        payload (dict): The original fulfillment response payload.
    Returns:
        dict: A simplified and renamed dictionary with the best fulfillment info.
    """
    try:
        options = (
            payload.get("data", {})
            .get("checkAvailability", {})
            .get("fulfillmentOptions", [])
        )
        for option in options:
            services = option.get("services", [])
            for service in services:
                availability = service.get("deliveryAvailabilityDetail", [])
                if availability and availability[0].get("status") == "AVAILABLE":
                    return {
                        "fulfillment_type": service.get("type"),
                        "availability_status": availability[0].get("status"),
                        "earliest_delivery_date": service.get(
                            "earliestAvailabilityDate"
                        ),
                    }
        return {}
    except Exception as e:
        logger.error(f"[get_fulfillment_info] Error extracting fulfillment info: {e}")
        return {}


async def out_of_stock_handling(oms_id: str, store_id: str, store_zip: str) -> dict:
    """
    Handles out of stock scenarios by recommending the alternative in-stock products.

    Args :
    oms_id (str): The Product Id currently user is searching for that is out of stock.
    store_id (str): Store Id currently user has selected.
    store_zip (str): Zipcode of the current user has been located.
    Returns :
      dict : A dictionary comprising alternative recommendations in-stock products if present, else empty dictionary.
    """

    recs_similar_products = await get_and_prepare_recs_similar_product(
        oms_id, store_id, store_zip
    )
    return recs_similar_products


async def get_and_prepare_recs_similar_product(
    oms_id: str, store_id: str, store_zip: str
) -> dict:
    """
    Calls the PIP alternative recommendations API to retrieve in-stock alternative products for a given OMS ID and store.
    The function processes the API response, extracts relevant product information, and formats the data for better understanding by the LLM.
    Args:
        oms_id (str): The Product ID for which alternative recommendations are requested.
        store_id (str): The ID of the store to check for in-stock alternatives.
        store_zip (str): The ZIP code of the store or user location.
    Returns:
        dict: A dictionary containing the formatted product recommendation data, or None if an error occurs.
    """

    try:
        response = await RecommendationDataProcessor.call_api_by_recommendation_type(
            oms_id, store_id, store_zip, "pipinstock"
        )
        products_list = []
        output = dict()
        products = response.get("products", [])
        for item in products:
            product = item.get("product", item)
            products_list.append(DataFormatUtils.extract_product(product))
        output["pip_alternatives"] = products_list
        recs_catalog_md = await format_rec_catalog(output, max_rows=48, max_cols=20)
        return {"Product Recommendation Data": recs_catalog_md}
    except Exception as e:
        logger.error(
            f"[get_fulfillment_and_aisle_and_bay_info] Error extracting products for PIP alternatives recommendations in fulfillment tool during out-of-stock handling: {e}"
        )
        return {"Product Recommendation Data": None}


async def get_ma_ffa_vendor_rapper_api_call(
    product_id: str, store_sku: str, special_order_sku: str, store_id: str
) -> Optional[dict]:
    """Fetches vendor information using the RAPPER API endpoint for FFA data."""
    try:
        store_id = str(store_id).zfill(4)
        url = ConfigurationManagerUtils.get_service_url(
            service_name="rapper-api-vendor-sku"
        )

        # Build column qualifiers
        channel_2_qualifier = f"{special_order_sku}_{store_id}_2"
        channel_5_qualifier = f"{special_order_sku}_8119_5"
        channel_1_qualifier = f"{store_sku}_{store_id}_1"

        payload = {
            "productId": product_id,
            "columnQualifiers": [
                channel_2_qualifier,
                channel_5_qualifier,
                channel_1_qualifier,
            ],
        }
        logger.info(
            f"Getting vendor info from RapperAPI prod for channel qualifiers: {channel_1_qualifier}, {channel_2_qualifier}, {channel_5_qualifier}"
        )

        response = await AsyncHttpClient.fetch_data(
            # url=ConfigurationManagerUtils.get_service_url("rapper-api-vendor-sku"),
            url=url,
            payload=payload,
            headers={"Content-Type": "application/json", "mesh": "true"},
        )

        if response is None:
            logger.warning("No response from RAPPER API to get vendor data.")
            return None
        else:
            data = response.json()
            rapper_response = data.get("response", {})

        product_data_list = rapper_response.get(product_id, [])

        result = {
            "channel_2_vendor": None,
            "channel_5_vendor": None,
            "channel_1_vendor": None,
        }

        # Parse the list of cell data
        for cell_data in product_data_list:
            column_qualifier = cell_data.get("columnQualifier")
            cell_value = cell_data.get("value")

            if not column_qualifier or not cell_value:
                continue

            try:
                value_json = json.loads(cell_value)
                vendors = value_json.get("vendors", [])

                if not vendors:
                    continue

                # Map to the correct channel
                if column_qualifier == channel_2_qualifier:
                    result["channel_2_vendor"] = vendors[0]
                elif column_qualifier == channel_5_qualifier:
                    result["channel_5_vendor"] = vendors[0]
                elif column_qualifier == channel_1_qualifier:
                    result["channel_1_vendor"] = vendors[0]
                else:
                    logger.info(f"Unknown qualifier: {column_qualifier}")

            except json.JSONDecodeError as e:
                logger.error(f"Error parsing cell value JSON: {e}")
                continue

        result["vendor_to_use"] = (
            result["channel_2_vendor"] or result["channel_5_vendor"]
        )

        return result

    except Exception as e:
        logger.error(f"Error in FFA rapper API response: {str(e)}", exc_info=True)
        return None


async def get_time_slots_bodfs(ffa_standard_ful_payload: dict) -> dict:
    """Fetches delivery time slots for BODFS fulfillment options."""
    zip_code = ffa_standard_ful_payload["items"][0]["deliveryZipCode"]
    start_date = datetime.now().strftime("%Y-%m-%d")
    end_date = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")

    ffa_standard_ful_payload["fulfillmentOptions"] = [
        {
            "requestedStartDate": start_date,
            "requestedEndDate": end_date,
            "lineIds": ["2"],
            "fulfillmentType": {"customerSelection": "delivery", "carrierMethod": "DA"},
            "fulfillmentAddress": {"zipCode": zip_code, "addressType": "residential"},
        }
    ]
    ffa_standard_ful_payload["items"][0]["lineId"] = "2"
    ffa_standard_ful_payload["items"][0]["subscriptionAvailable"] = False
    ffa_standard_ful_payload["sellingLocation"] = "8119"

    enriched_response_data = await GenericUtils.get_ffa_fulfillment(
        ffa_standard_ful_payload, standard_fulfillment_flag=True
    )
    response_data = (
        enriched_response_data
        if isinstance(enriched_response_data, dict)
        else enriched_response_data.json()
    )
    # Extract serviceWindows
    try:
        all_slots = []
        for option in response_data.get("fulfillmentOptions", []):
            if option.get("fulfillmentType", {}).get("carrierMethod") == "DA":
                services = option.get("services", [])
                for service in services:
                    slots = service.get("slots", [])
                    for slot in slots:
                        slots_details = slot.get("slotDetails", [])
                        for detail in slots_details:
                            slot_info = {
                                "delivery_window_date": detail.get("date"),
                                # "slot_charge": detail.get("slotCharge"),
                                "delivery_window_charge": detail.get("vehicleCharge"),
                            }
                            all_slots.append(slot_info)
        return all_slots
    except Exception as e:
        logger.error(f"Error extracting serviceWindows: {e}")
        return {"delivery_window_date": "N/A", "delivery_window_charge": "N/A"}
