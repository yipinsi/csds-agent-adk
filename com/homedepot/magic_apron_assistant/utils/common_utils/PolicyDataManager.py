import asyncio
import json
import logging
import aiofiles
from google.cloud import storage

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.SchedulerUtils import SchedulerUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.CloudStorageUtils import CloudStorageUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.RedisUtils import RedisUtils

logger = logging.getLogger(__name__)

class PolicyDataManager:
    POLICY_TOPICS_KEY = "policy_and_customer_service_topics"
    WEBPAGES_METADATA_KEY = "webpages_metadata"
    GCS_BUCKET = None
    GCS_PATH = None

    POLICY_TOPICS_FILENAME = None
    WEBPAGES_METADATA_FILENAME = None

    @staticmethod
    async def initialize():
        """
        Loads policy data at app start and schedules refresh job.
        """
        # Initial load

        policy_config = ConfigurationManagerUtils.config_data.get("policy_data", {})

        PolicyDataManager.GCS_BUCKET = policy_config["gcs_bucket"]
        PolicyDataManager.GCS_PATH = policy_config["gcs_path"]

        PolicyDataManager.POLICY_TOPICS_FILENAME = policy_config["policy_topics_filename"]
        PolicyDataManager.WEBPAGES_METADATA_FILENAME = policy_config["webpages_metadata_filename"]

        await PolicyDataManager.refresh_policy_data_from_gcs()

        # Schedule refresh job
        cron_configs = policy_config.get("refresh_interval_cron", {'day': '15'})

        await SchedulerUtils.add_job(PolicyDataManager.refresh_policy_data_from_gcs, **cron_configs)

        logger.info("Scheduled policy data refresh job.")

    @staticmethod
    async def refresh_policy_data_from_gcs():
        """
        Downloads the two referenced JSON files from GCS and loads them into Redis.
        """
        try:


            CloudStorageUtils.download_blob(PolicyDataManager.GCS_BUCKET,
                        f"{PolicyDataManager.GCS_PATH}/{PolicyDataManager.POLICY_TOPICS_FILENAME}",
                                        PolicyDataManager.POLICY_TOPICS_FILENAME)
            CloudStorageUtils.download_blob(PolicyDataManager.GCS_BUCKET,
                                            f"{PolicyDataManager.GCS_PATH}/{PolicyDataManager.WEBPAGES_METADATA_FILENAME}",
                                            PolicyDataManager.WEBPAGES_METADATA_FILENAME)


            await PolicyDataManager.insert_file_data_to_redis(PolicyDataManager.POLICY_TOPICS_FILENAME, PolicyDataManager.POLICY_TOPICS_KEY)
            await PolicyDataManager.insert_file_data_to_redis(PolicyDataManager.WEBPAGES_METADATA_FILENAME, PolicyDataManager.WEBPAGES_METADATA_KEY)

            logger.info("Policy data and webpages metadata loaded into Redis.")
        except Exception as e:
            logger.error(f"Failed to refresh policy data from GCS: {e}")

    @staticmethod
    async def insert_file_data_to_redis(file_path, redis_key):
        try:
            async with aiofiles.open(file_path, mode='r') as f:
                f_configs = await f.read()
            data = json.loads(f_configs)
            await RedisUtils.set_dict_value(redis_key, data)
            logger.info(f"Data from {file_path} loaded into Redis under key {redis_key}.")
        except Exception as e:
            logger.error(f"Failed to load data from {file_path} into Redis: {e}")

    @staticmethod
    async def get_policy_data_from_redis():
        try:
            return await RedisUtils.get_dict_value(PolicyDataManager.POLICY_TOPICS_KEY)
        except Exception as e:
            logger.error(f"Error fetching policy data from redis: {e}")
            return {}

    @staticmethod
    async def get_webpages_metadata_from_redis():
        try:
            return await RedisUtils.get_dict_value(PolicyDataManager.WEBPAGES_METADATA_KEY)
        except Exception as e:
            logger.error(f"Error fetching webpages metadata from redis: {e}")
            return {}



