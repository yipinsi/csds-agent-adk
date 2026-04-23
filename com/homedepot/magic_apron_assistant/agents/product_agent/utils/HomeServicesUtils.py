"""

Utility class for handling Home Services related functionality including:
- Service identifier lookups
- Service URL generation with catalog caching
- Install SKU processing
- Pro Referral processing
- Service add-on organization

"""

import logging
import re
from typing import Any, Dict, Optional

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient

logger = logging.getLogger(__name__)

# Constants
PRO_REFERRAL_WHAT_TO_EXPECT = (
    "After completing your purchase, you'll be contacted by 1-5 Pro Referral pros. "
    "Choose the one that's best for your needs, and then work with them to arrange "
    "schedules, payments, and all other details of the job."
)

DEFAULT_SERVICE_URL = "https://www.homedepot.com/services?vfrom=magicapron"
DEFAULT_SERVICE_TITLE = "Home Depot Services"

# Home Services Search API default query parameters
HOME_SERVICES_SEARCH_DEFAULT_TEST_GROUP = "programpages"
HOME_SERVICES_SEARCH_DEFAULT_SIZE = 5


class HomeServicesUtils:
    """
    Utility class for Home Services operations including service lookups,
    URL generation, and processing service add-ons.
    """

    # ==================== Service Identifier & URL Generation ====================

    @staticmethod
    async def _get_home_services_api_token() -> Optional[str]:
        """
        Generates a Pro Referral API token for each request.
        Returns:
            Optional[str]: Bearer token if successful, None otherwise.
        """
        try:
            # Get client key from Google Vault
            client_key = ConfigurationManagerUtils.get_service_key(service_name="home-services-search")

            if not client_key:
                logger.error("Failed to retrieve Home services client secret from Google Vault")
                return None

            # Get auth URL and client ID from config
            auth_url = ConfigurationManagerUtils.get_service_auth_url(service_name="home-services-search")

            if not auth_url:
                logger.error("Failed to retrieve Home Services auth URL from configuration")
                return None

            # Prepare token request headers
            headers = {
                'Content-Type': Constants.CONTENT_TYPE_FORM_URLENCODED
            }

            # OAuth2 credentials in the body as form data
            payload = {
                'grant_type': 'client_credentials',
                'client_id': Constants.HOME_SERVICES_API_CLIENT_ID,
                'client_secret': client_key
            }

            logger.info(f"Requesting new Home services token from {auth_url}")

            # Make token request
            response = await AsyncHttpClient.fetch_data(
                url=auth_url,
                payload=payload,
                headers=headers
            )

            if response and response.status_code == 200:
                token_data = response.json()
                access_token = token_data.get("access_token")

                if access_token:
                    logger.info("Successfully generated Home Services token")
                    return access_token
                else:
                    logger.error("No access_token in Home Servicesresponse")
                    return None
            else:
                logger.error(f"Failed to get Home Services token. Status: {response.status_code if response else 'No response'}")
                return None

        except Exception as e:
            logger.error(f"Error generating Home Services token: {str(e)}", exc_info=False)
            return None

    @staticmethod
    async def get_service_identifier(query: str, test_group: str = None, size: int = None) -> Optional[str]:
        """
        Fetches the service identifier for a given search query with bearer token authentication.

        Args:
            query (str): The search query (e.g., program category).
            test_group (str, optional): Test group parameter. Defaults to HOME_SERVICES_SEARCH_DEFAULT_TEST_GROUP.
            size (int, optional): Number of results to return. Defaults to HOME_SERVICES_SEARCH_DEFAULT_SIZE.

        Returns:
            Optional[str]: Service identifier if found, None otherwise.
        """
        try:
            # Get Pro Referral token
            token = await HomeServicesUtils._get_home_services_api_token()

            if not token:
                logger.error("Failed to obtain Home services api token, cannot search for service identifier")
                return None

            # Get base search URL from configuration
            hs_search_url_base = ConfigurationManagerUtils.get_service_url(service_name="home-services-search")

            # Use default values if not provided
            if test_group is None:
                test_group = HOME_SERVICES_SEARCH_DEFAULT_TEST_GROUP
            if size is None:
                size = HOME_SERVICES_SEARCH_DEFAULT_SIZE

            # Build the complete URL with query parameters
            hs_search_url = f"{hs_search_url_base}?query={query}&test_group={test_group}&size={size}"

            # Prepare headers with bearer token
            headers = {
                'Authorization': f'Bearer {token}'
            }

            logger.info(f"Searching for service identifier with query: {query}, test_group: {test_group}, size: {size}")
            response = await AsyncHttpClient.send_get_request(url=hs_search_url, headers=headers)
            data = response.json()

            service_identifier = data.get("results", [])[0].get("service_identifier", None) if data.get("results") else None

            if service_identifier:
                logger.info(f"Found service identifier '{service_identifier}' for query '{query}'")
            else:
                logger.warning(f"No service identifier found for query '{query}'")

            return service_identifier

        except Exception as e:
            logger.error(f"Error fetching service identifier for query '{query}': {str(e)}", exc_info=False)
            return None

    @staticmethod
    async def get_home_service_url_info(
        service_identifier: Optional[str],
        force_refresh: bool = False
    ) -> Dict[str, Any]:
        """
        Given a service identifier, return service URL and related metadata.

        Args:
            service_identifier (str): The service identifier to look up.
            force_refresh (bool): If True, force a refresh of the cache before lookup.

        Returns:
            dict: Contains service_url, service_title, provider, slug, category_title.
                  Returns default values if service_identifier is None or not found.
        """
        default_url_info = {
            "service_url": DEFAULT_SERVICE_URL,
            "service_title": DEFAULT_SERVICE_TITLE,
        }

        try:
            if service_identifier is None:
                logger.warning("Service identifier is None, returning default URL info")
                return default_url_info

            details = await HomeServicesUtils.get_service_details(
                service_identifier
            )

            if not details:
                logger.warning(f"No service details found for identifier '{service_identifier}'")
                return default_url_info

            slug = details.get("slug", "")

            if slug:
                # Build service URL with MAA tracking parameter
                service_url = f"https://www.homedepot.com/services/c/{slug}/{service_identifier}?vfrom=magicapron"

                url_info = {
                    "service_url": service_url,
                    "service_title": details.get("title"),
                    "provider": details.get("provider", ""),
                    "slug": slug,
                    "category_title": details.get("categoryTitle", ""),
                }

                logger.info(f"Generated service URL for identifier '{service_identifier}': {service_url}")
                return url_info
            else:
                logger.warning(f"No slug found for service identifier '{service_identifier}'")
                return default_url_info

        except Exception as e:
            logger.error(
                f"Error fetching home service URL info for identifier '{service_identifier}': {str(e)}",
                exc_info=False
            )
            return default_url_info

    @staticmethod
    async def get_service_details(
        service_identifier: str
    ) -> Optional[Dict[str, Any]]:
        """
        Return details for a service/category serviceId from the service catalog.

        Args:
            service_identifier (str): The service identifier.

        Returns:
            Optional[Dict[str, Any]]: Service details including slug, provider, title, etc.
        """
        data = "no data yet"
        try:
            url = ConfigurationManagerUtils.get_service_url(service_name="home-services-catalog")

            client_key = ConfigurationManagerUtils.get_service_key(service_name="home-services-catalog")

            headers = {"X-API-KEY": client_key}

            api_result = await AsyncHttpClient.send_get_request(url=url, headers=headers)
            data = api_result.json()

            normalized = HomeServicesUtils._normalize_catalog(data)
            lookup_map = normalized.get("lookup", {})
            if not lookup_map:
                logger.warning(f"Lookup map is empty in normalized catalog. Data from API: %s", data)
                return None

            entry = lookup_map.get(service_identifier)

            if not entry:
                logger.warning(f"Service identifier '{service_identifier}' not found in catalog")
                return None

            return {
                "serviceIdentifier": service_identifier,
                "slug": entry.get("slug"),
                "provider": entry.get("provider"),
                "title": entry.get("title"),
                "categoryTitle": entry.get("categoryTitle"),
                "externalServicePageUrl": entry.get("externalServicePageUrl")
            }

        except Exception as e:
            logger.error(f"Error getting service details for '{service_identifier}': {str(e)}", exc_info=False)
            logger.warning(f"Lookup map is empty in normalized catalog. Data from API: %s", data)

            return None

    # ==================== Service Add-On Processing ====================

    @staticmethod
    async def organize_service_add_on(service_add_on: dict, include_raw: bool = False) -> dict:
        """
        Organizes service add-on data including install SKUs and pro referral information.

        Args:
            service_add_on (dict): Raw service add-on data from API.
            include_raw (bool): If True, includes raw data; otherwise processes it.

        Returns:
            dict: Organized service add-on data with install_skus and pro_referral.
        """
        services = {}
        src = (service_add_on.get("data", {}).get("serviceAddOns", {}) or {})

        install_skus = (src.get("attachLabor") or {}).get("installSkus", [])
        pro_referral = src.get("proReferrals", None)

        # Process install SKUs
        if install_skus:
            if include_raw:
                services["install_skus"] = install_skus
            else:
                services["install_skus"] = []
                for sku in install_skus:
                    price_includes, install_process = HomeServicesUtils.extract_install_sku_data(sku)

                    sku_data = {
                        "install_sku_id": sku.get("installSku", ""),
                        "eligibility": sku.get("eligibility", ""),
                        "price": sku.get("installRetailPrice", {}).get("price", "") if sku.get("installRetailPrice") else "",
                        "service_type": sku.get("serviceType", ""),
                        "price_includes": price_includes,
                        "install_process": install_process
                    }

                    services["install_skus"].append(sku_data)

        # Process pro referral
        if pro_referral and len(pro_referral) > 0:
            pro_referral_data = pro_referral[0].copy()
            pro_referral_data["what_to_expect"] = PRO_REFERRAL_WHAT_TO_EXPECT

            # Note: The original code had a bug with .get[] instead of .get()
            # This is the corrected version
            service_identifier = pro_referral_data.get("serviceIdentifier", None)
            if service_identifier:
                # Note: This should be await in async context
                # For now, we'll just include the identifier
                logger.info(f"Pro referral service identifier: {service_identifier}")
                service_url_info = await HomeServicesUtils.get_home_service_url_info(service_identifier)
                pro_referral_data["home_service_url_info"] = service_url_info

            services["pro_referral"] = pro_referral_data

        return services

    @staticmethod
    def extract_install_sku_data(install_sku: dict) -> tuple:
        """
        Extracts price includes and install process from install SKU data.

        Args:
            install_sku (dict): Install SKU data containing doItForMe information.

        Returns:
            tuple: (price_includes: List[str], install_process: List[str])
        """
        price_includes = []
        install_process = []

        do_it_for_me = install_sku.get("doItForMe", None)

        if do_it_for_me:
            price_includes_raw = (do_it_for_me.get("priceIncludes") or  [])
            install_process_raw = (do_it_for_me.get("installProcess") or [])

            for price_include in price_includes_raw:
                short_text = price_include.get("shortText", "")
                if short_text:
                    price_includes.append(short_text)

            for process in install_process_raw:
                long_text = process.get("longText", "")
                if long_text:
                    install_process.append(long_text)

        return price_includes, install_process

    # ==================== Product Integration ====================

    @staticmethod
    async def enrich_product_with_home_services(
        product_data: dict,
        service_program_category: Optional[str]
    ) -> dict:
        """
        Enriches product data with home services URL information.

        Args:
            product_data (dict): Product data dictionary to enrich.
            service_program_category (str): Program category for service lookup.

        Returns:
            dict: Updated product data with home_service_url_info.
        """
        parsed_service_program_category = (re.sub(r"/[^/]+$", "", service_program_category.strip()) if service_program_category else None)
        if parsed_service_program_category:
            service_identifier = await HomeServicesUtils.get_service_identifier(parsed_service_program_category)
            service_url_info = await HomeServicesUtils.get_home_service_url_info(service_identifier)
        else:
            service_url_info = {
                "service_url": DEFAULT_SERVICE_URL,
                "service_title": DEFAULT_SERVICE_TITLE,
            }

        # Add to installation_services
        # if "installation_services" not in product_data:
        product_data["installation_services"] = {}

        product_data["installation_services"]["home_service_url_info"] = service_url_info

        return product_data


    @staticmethod
    def _normalize_catalog(raw: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize raw service catalog payload to a structured format.

        Returns:
            dict: {
                "categories": [...],
                "lookup": { serviceId: { slug, serviceId, provider, title, ... } }
            }
        """
        categories = raw.get("group", {}).get("serviceCategories", []) or []
        norm_categories = []
        lookup: Dict[str, Any] = {}

        for cat in categories:
            cat_title = cat.get("title")
            hub_slug = cat.get("hubPageSlug")
            cat_service_id = cat.get("serviceId")
            pages_out = []

            for p in (cat.get("pages") or []):
                entry = {
                    "slug": p.get("slug"),
                    "serviceId": p.get("serviceId"),
                    "provider": p.get("provider"),
                    "title": p.get("title"),
                    "externalServicePageUrl": p.get("externalServicePageUrl"),
                    "categoryTitle": cat_title
                }
                pages_out.append(entry)

                sid = entry.get("serviceId")
                if sid:
                    lookup[sid] = entry

            norm_categories.append({
                "title": cat_title,
                "hubPageSlug": hub_slug,
                "serviceId": cat_service_id,
                "pages": pages_out
            })

            # Allow lookup by category serviceId too
            if cat_service_id:
                lookup[cat_service_id] = {
                    "slug": hub_slug,
                    "serviceId": cat_service_id,
                    "provider": None,
                    "title": cat_title,
                    "externalServicePageUrl": None,
                    "categoryTitle": cat_title
                }

        return {"categories": norm_categories, "lookup": lookup}
