import asyncio
import logging
import time
from com.homedepot.magic_apron_assistant.external_services.rest.search.RehubConfigService import RehubConfigService
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.LLMModelRegistry import LLMModelRegistry
from com.homedepot.magic_apron_assistant.utils.common_utils.SchedulerUtils import SchedulerUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.RedisUtils import RedisUtils

logger = logging.getLogger(__name__)


class RehubConfigOrchestrator:

    lock = asyncio.Lock()

    @staticmethod
    async def initialize():
        """
        Loads configuration options at startup.
        """
        try:

            logger.info("Loading configuration options on startup")

            ConfigurationManagerUtils.config_data.get('config_service')['configs'] = {}
            application_name = ConfigurationManagerUtils.config_data.get('config_service', {}).get('application_name')
            project = ConfigurationManagerUtils.project_name
            region = ConfigurationManagerUtils.region

            config_service_url = ConfigurationManagerUtils.config_data.get('config_service', {}).get('url')
            config_service_bucket = ConfigurationManagerUtils.config_data.get('config_service', {}).get('gcs_bucket')
            config_service_path = ConfigurationManagerUtils.config_data.get('config_service', {}).get('gcs_path')


            RehubConfigService.initialize(application_name, project, region,
                                            base_url=config_service_url, gcs_bucket=config_service_bucket,
                                            gcs_path=config_service_path
                                            )

            config_service_configs = await RehubConfigService.get_configs_from_config_service()
            await RedisUtils.set_dict_value("rehub_configs", config_service_configs)
            # Update the AB cookie to LLM model mappings
            await LLMModelRegistry.populate_ab_cookie_llm_model_mapping(config_service_configs)
            # ConfigurationManagerUtils.config_data.get('config_service')['configs'] = config_service_configs
            logger.info("Configuration options loaded successfully")

            refresh_interval_cron = ConfigurationManagerUtils.config_data.get('config_service', {}).get('refresh_interval_cron', {'minute': '*/30'})

            await SchedulerUtils.add_job(
                RehubConfigOrchestrator.refresh_and_sync_configs,
                **refresh_interval_cron
            )

        except Exception as e:
            logger.error(f"Error loading configuration options on startup: {e}")

    @staticmethod
    async def get_config_service_configs():
        try:
            configs = await RedisUtils.get_dict_value("rehub_configs")
            return configs
        except Exception as e:
            logger.error(f"Error fetching config_service configs from redis: {e}")
            return {}

    @staticmethod
    async def get_config_service_metadata():
        try:
            configs = await RehubConfigOrchestrator.get_config_service_configs()
            config_metadata = ConfigurationManagerUtils.config_data.get('config_service', {})
            config_metadata['configs'] = configs
            config_metadata['last_refreshed'] = await RedisUtils.get_value("rehub_configs_last_refreshed")

            return config_metadata
        except Exception as e:
            logger.error(f"Error fetching config_service configs: {e}")
            return {}

    @staticmethod
    async def get_value_from_config_service(key, default_value=None):
        try:
            configs = await RehubConfigOrchestrator.get_config_service_configs()
            return configs.get(key, default_value)
        except Exception as e:
            logger.error(f"Error fetching value: {key} from config service: {e}")
            return default_value

    @staticmethod
    async def is_feature_switch_enabled(feature_switch):
        try:
            feature_enabled = await RehubConfigOrchestrator.get_value_from_config_service(feature_switch)
            ### Default to enabled if the value is not present
            if feature_enabled is None or feature_enabled.lower() == "y":
                return True
            else:
                return False
        except Exception as e:
            logger.error(f"Error fetching value: {feature_switch} from config service: {e}")
            return True

    @staticmethod
    async def is_feature_switch_enabled_default_false(feature_switch):
        try:
            feature_enabled = await RehubConfigOrchestrator.get_value_from_config_service(feature_switch)
            ### Default to disabled if the value is not present
            if feature_enabled is None or feature_enabled.lower() == "n":
                logger.info(f"Feature switch {feature_switch} disabled")
                return False
            else:
                logger.info(f"Feature switch {feature_switch} enabled")
                return True
        except Exception as e:
            logger.error(f"Error fetching value: {feature_switch} from config service: {e}")
            return False

    @staticmethod
    async def refresh_and_sync_configs():
        """
        Refresh configuration and ensure synchronization across workers.
        """
        try:
            logger.info("Refreshing configuration from config service.")
            refreshed_configs = await RehubConfigService.get_configs_from_config_service()

            if refreshed_configs is not None:
                # Update Redis with the refreshed configuration
                await RedisUtils.set_dict_value("rehub_configs", refreshed_configs)
                await RedisUtils.set_value("rehub_configs_last_refreshed",
                                           time.strftime('%Y-%m-%d %H:%M:%S %Z', time.localtime(time.time())))

                # Update the AB cookie to LLM model mappings
                await LLMModelRegistry.populate_ab_cookie_llm_model_mapping(refreshed_configs)

                logger.info("Configuration refreshed and synchronized successfully.")
            else:
                logger.warning("No refreshed configuration available.")
        except Exception as e:
            logger.error(f"Error during configuration refresh and synchronization: {e}")
