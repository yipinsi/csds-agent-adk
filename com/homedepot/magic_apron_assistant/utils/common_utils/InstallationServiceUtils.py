import logging
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import SERVICE_ADD_ONS_QUERY
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)


class InstallationServiceUtils:
    """
    Utility class to check if products have installation services available.
    
    Used by the ISQ (Initial Suggested Questions) flow to determine whether
    to inject an installation-related question into the suggested questions list.

    Services checked via SERVICE_ADD_ONS_QUERY:
    1. ProReferrals - Professional installation referral services
    2. Attach Labor - In-store assembly/installation SKUs
    3. Sell Furnish Install (SFI) - HD Home Services installations
    """

    @staticmethod
    async def has_installation_services(item_id: str, store_id: str = None) -> bool:
        """
        Check if a product has any installation services available.
        
        Args:
            item_id (str): The product's OMS ID
            store_id (str, optional): The store ID. Defaults to Constants.DEFAULT_STORE_ID if not provided.
            
        Returns:
            bool: True if any installation service is available, False otherwise.
        """
        try:
            # Default to configured store if no store_id provided
            if not store_id:
                store_id = Constants.DEFAULT_STORE_ID
                logger.debug(f"Using default store_id={store_id} for item_id={item_id}")
            
            logger.info(f"Checking installation services for item_id={item_id}, store_id={store_id}")
            
            url = ConfigurationManagerUtils.get_service_url(service_name="product-information-edge")
            variables = {
                "itemId": item_id,
                "storeId": store_id
            }
            
            response = await AsyncHttpClient.fetch_data(
                url,
                payload={"query": SERVICE_ADD_ONS_QUERY, "variables": variables},
                headers=Constants.GRAPHQL_HEADERS
            )
            
            json_data = response.json()
            
            if 'errors' in json_data:
                logger.warning(f"GraphQL errors in serviceAddOns query: {json_data['errors']}")
                return False
            
            service_addons = json_data.get('data', {}).get('serviceAddOns', {})
            
            if not service_addons:
                return False
            
            # Check for ProReferrals
            pro_referrals = service_addons.get('proReferrals', [])
            if pro_referrals and any(referral.get('available') for referral in pro_referrals):
                available_services = [r.get('serviceDisplayName') for r in pro_referrals if r.get('available')]
                logger.info(f"ProReferrals available for item_id={item_id}: {', '.join(str(s) for s in available_services)}")
                return True
            
            # Check for attach labor (in-store assembly/installation)
            attach_labor = service_addons.get('attachLabor', {})
            install_skus = attach_labor.get('installSkus', []) if attach_labor else []
            if install_skus and any(sku.get('eligibility', {}).get('isInstallAvailable') for sku in install_skus):
                logger.info(f"Attach Labor installation available for item_id={item_id}")
                return True
            
            # Check for Sell Furnish Install (HD Home Services)
            sell_furnish_install = service_addons.get('sellFurnishInstall', {})
            if sell_furnish_install:
                installation_service_type = sell_furnish_install.get('installationServiceType')
                if installation_service_type:
                    logger.info(f"Sell Furnish Install available for item_id={item_id}: {installation_service_type}")
                    return True
            
            logger.info(f"No installation services available for item_id={item_id}")
            return False
            
        except Exception as e:
            logger.error(f"Error checking installation services for item_id={item_id}: {e}", exc_info=True)
            return False
