import os
import logging
import redis.asyncio as redis
import json
import asyncio
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)

class RedisUtils:

    _instance = None
    """
       In a local environment, use a simple dictionary to simulate Redis
       This avoids the need for an actual Redis server during local development
       and testing.
    """
    #### To actually use redis in local environment, set this to False
    MOCK_REDIS = True if os.getenv("ENV") == "LOCAL" else False
    #MOCK_REDIS = True
    local_redis_copy = {}

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls, *args, **kwargs)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "_initialized"):

            if self.MOCK_REDIS:
                self.client = None
                logger.info("Running in LOCAL environment, using local dictionary for Redis simulation.")
            else:
                self.client = redis.Redis()

            self._initialized = True

    @classmethod
    async def set_value(cls, key, value):
        """Set a value in Redis."""

        lock_name = f"{key}_lock"
        lock = None

        try:
            # Check if we are in a local environment
            if cls._instance.MOCK_REDIS:
                cls._instance.local_redis_copy[key] = value
                logger.info(f"Key '{key}' set in local Redis simulation.")
            else:
                # If not local, proceed to set the value in Redis
                lock = cls._instance.client.lock(lock_name, blocking_timeout=10)
                if await lock.acquire():
                    try:
                        await cls._instance.client.set(key, value)
                        logger.info(f"Key '{key}' set in Redis")
                    finally:
                        await lock.release()
        except Exception as e:
            logger.error(f"Error setting value in Redis: {e}")


    @classmethod
    async def get_value(cls, key):
        """Get a value from Redis."""

        # Check if we are in a local environment
        if cls._instance.MOCK_REDIS:
            return cls._instance.local_redis_copy.get(key)
        else:
        # If not local, proceed to get the value from Redis
            try:
                value = await cls._instance.client.get(key)
                return value.decode('utf-8') if value else None
            except Exception as e:
                logger.error(f"Error getting value from Redis: {e}")
                return None

    @classmethod
    async def delete_key(cls, key):
        """Delete a key from Redis."""
        try:
            if cls._instance.MOCK_REDIS:
                # Delete key from local Redis simulation
                if key in cls._instance.local_redis_copy:
                    del cls._instance.local_redis_copy[key]
                    logger.info(f"Key '{key}' deleted from local Redis simulation.")
            else:
                # Delete key from actual Redis
                await cls._instance.client.delete(key)
                logger.info(f"Key '{key}' deleted from Redis.")
        except Exception as e:
            logger.error(f"Error deleting key '{key}': {e}")

    @classmethod
    async def close(cls):
        """Close the Redis connection."""
        if not cls._instance.MOCK_REDIS:
            await cls._instance.client.close()

    @classmethod
    async def set_dict_value(cls, key, value_dict):
        """Set a dictionary value in Redis."""
        if isinstance(value_dict, dict):
            await cls._instance.set_value(key, json.dumps(value_dict))

    @classmethod
    async def get_dict_value(cls, key):
        """Get a dictionary value from Redis."""
        value = await cls._instance.get_value(key)
        return json.loads(value) if value else {}
