import asyncio
import random

import aiofiles
import json
import logging
import requests
import time
from redis.exceptions import LockError
from google.api_core.exceptions import TooManyRequests

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.CloudStorageUtils import CloudStorageUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks
from com.homedepot.magic_apron_assistant.utils.database_utils.RedisUtils import RedisUtils

logger = logging.getLogger(__name__)


class RehubConfigService:

    GCS_BUCKET = None
    GCS_PATH = None

    application_name = None
    project = None
    region = None
    config_service_endpoint = None
    instance = None

    @staticmethod
    def initialize(application_name, project, region, base_url, gcs_bucket, gcs_path):

        RehubConfigService.application_name = application_name
        RehubConfigService.region = region
        RehubConfigService.GCS_BUCKET = gcs_bucket
        RehubConfigService.GCS_PATH = gcs_path
        instance = ConfigurationManagerUtils.instance

        if project == 'hd-srch-prod' and instance is not None and  "beta" in instance:
            project = f"{project}-beta"
            RehubConfigService.project = project
        else:
            RehubConfigService.project = project

        RehubConfigService.config_service_endpoint = f"{base_url}/{application_name}/{project}-{region}"

    @staticmethod
    async def get_configs_from_config_service():

        try:
            logger.info("Fetching configuration from config service")
            request_url = RehubConfigService.config_service_endpoint
            response = await AsyncHttpClient.send_get_request(request_url, headers={})
            data = response.json()

            config_service_configs = data.get('propertySources')[0].get('source', None)

            if not config_service_configs:
                config_service_configs = await asyncio.create_task(RehubConfigService.download_configs_from_gcs())
            else:
                asyncio.create_task(RehubConfigService.upload_configs_to_gcs_with_lock(config_service_configs))
                logger.info("Configuration fetched from config service")

            return config_service_configs

        except Exception as e:
            logger.error(f"Error fetching configuration from config service: {e}")
            config_service_configs = await asyncio.create_task(RehubConfigService.download_configs_from_gcs())
            return config_service_configs


    @staticmethod
    async def upload_configs_to_gcs_with_lock(configs):
        """
        function to upload configs to GCS with a distributed lock
        """
        lock_name = "gcs_upload_lock"
        lock_ttl = 60  # Lock time-to-live in seconds

        try:
            if RedisUtils._instance.client is None:
                logger.warning("Redis client is not initialized. Using local Redis simulation.")
                if lock_name in RedisUtils._instance.local_redis_copy:
                    logger.warning("Lock already exists in local Redis simulation. Skipping upload.")
                    return
                RedisUtils._instance.local_redis_copy[lock_name] = True
                try:
                    logger.info("Local lock acquired. Uploading configuration to GCS.")
                    await RehubConfigService.upload_configs_to_gcs(configs)
                    logger.info("Configuration uploaded to GCS.")
                finally:
                    del RedisUtils._instance.local_redis_copy[lock_name]
                    logger.info("Local lock released.")
            else:
                lock = RedisUtils._instance.client.lock(lock_name, blocking_timeout=lock_ttl)
                if await lock.acquire():
                    try:
                        logger.info("Redis lock acquired. Uploading configuration to GCS.")
                        await RehubConfigService.upload_configs_to_gcs(configs)
                        logger.info("Configuration uploaded to GCS.")
                    finally:
                        await lock.release()
                        logger.info("Redis lock released.")
                else:
                    logger.warning("Redis lock acquire failed.")

        except Exception as e:
            logger.exception("Unexpected error in upload_configs_to_gcs_with_lock in RehubConfigService: %s", str(e), exc_info=True)
            raise

    @staticmethod
    async def upload_configs_to_gcs(configs):

        max_retries = 2     # Number of maximum retries
        backoff_factor = 2  # Backoff factor for exponential backoff
        initial_delay = 5   # Initial delay in seconds

        try:
            logger.info("Uploading configuration to GCS")
            env = f"{RehubConfigService.project}-{RehubConfigService.region}"
            bucket = RehubConfigService.GCS_BUCKET
            blob_path = RehubConfigService.GCS_PATH.format(env)

            config_file = 'configs.json'

            async with aiofiles.open(config_file, mode='w') as f:
                await f.write(json.dumps(configs))

            for attempt in range(max_retries):
                try:
                    CloudStorageUtils.upload_blob(bucket, config_file, blob_path)
                    logger.info("Configuration uploaded to GCS")
                    return
                except TooManyRequests as e:
                    delay = initial_delay * (backoff_factor ** attempt) + random.uniform(0, 1)
                    logger.warning(f"Rate limit exceeded. Retrying in {delay:.2f} seconds... (Attempt {attempt + 1}/{max_retries})")
                    await asyncio.sleep(delay)
                except Exception as e:
                    raise
            logger.error("Max retries exceeded. Failed to upload configuration to GCS.")

        except Exception as e:
            logger.error(f"Error uploading configuration to GCS: {e}")

    @staticmethod
    async def download_configs_from_gcs():
        try:
            logger.info("Downloading configuration from GCS")
            env = f"{RehubConfigService.project}-{RehubConfigService.region}"
            bucket = RehubConfigService.GCS_BUCKET
            blob_path = RehubConfigService.GCS_PATH.format(env)

            config_file = 'configs.json'

            CloudStorageUtils.download_blob(bucket, blob_path, config_file)

            async with aiofiles.open(config_file, mode='r') as f:
                f_configs = await f.read()
            configs = json.loads(f_configs)
            logger.info("Configuration downloaded from GCS")
            return configs

        except Exception as e:
            logger.error(f"Error downloading configuration from GCS: {e}")
            return None
