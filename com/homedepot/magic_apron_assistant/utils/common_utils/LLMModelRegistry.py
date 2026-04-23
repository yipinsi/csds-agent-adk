import logging
from typing import Dict, Optional
import json

from com.homedepot.magic_apron_assistant.constants.Constants import AB_COOKIE_LLM_MODEL_CONFIG_KEY
from com.homedepot.magic_apron_assistant.utils.database_utils.RedisUtils import RedisUtils

logger = logging.getLogger(__name__)


class LLMModelRegistry:
    # Single Redis key for storing all mappings
    REDIS_MAPPINGS_KEY = "ab_cookie_llm_model"

    @staticmethod
    async def populate_ab_cookie_llm_model_mapping(configs=None) -> None:
        """
        Parses the 'abCookieValuesByLlmModel' configuration and stores the mapping in Redis as JSON.

        Args:
            configs: Optional pre-fetched configurations. If None, will fetch from Redis.
        """
        try:
            # Use provided configs or fetch from Redis
            if configs is None:
                configs = await RedisUtils.get_dict_value("rehub_configs") or {}

            ab_cookie_llm_model_config = configs.get(AB_COOKIE_LLM_MODEL_CONFIG_KEY)

            if not ab_cookie_llm_model_config:
                logger.warning(f"No {AB_COOKIE_LLM_MODEL_CONFIG_KEY} configuration found")
                return

            # Parse the configuration string into a dictionary
            new_mappings = {}
            for model_entry in ab_cookie_llm_model_config.split(","):
                if model_entry.strip():
                    model_parts = model_entry.split("|")
                    if len(model_parts) == 2:
                        cookie_value = model_parts[0].strip()
                        model_name = model_parts[1].strip()
                        new_mappings[cookie_value] = model_name

            if not new_mappings:
                logger.warning(f"No valid mappings found in {AB_COOKIE_LLM_MODEL_CONFIG_KEY} configuration")
                return

            # Store all mappings in a single Redis key as JSON
            await RedisUtils.set_dict_value(LLMModelRegistry.REDIS_MAPPINGS_KEY, new_mappings)

            logger.info(f"Updated AB cookie LLM model mappings with {len(new_mappings)} entries")

        except Exception as e:
            logger.error(f"Error populating AB cookie LLM model mapping: {e}", exc_info=True)

    @staticmethod
    async def get_model_for_cookie(cookie_value: str) -> Optional[str]:
        """
        Retrieves the model name for a given AB test cookie value from Redis.
        """
        try:
            mappings = await RedisUtils.get_dict_value(LLMModelRegistry.REDIS_MAPPINGS_KEY)
            model_name = mappings.get(cookie_value)

            if not model_name:
                logger.debug(f"No model mapping found for cookie value {cookie_value}")

            return model_name

        except Exception as e:
            logger.error(f"Error retrieving model for cookie value {cookie_value}: {e}", exc_info=True)
            return None