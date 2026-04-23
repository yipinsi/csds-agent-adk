import logging

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.SchedulerUtils import SchedulerUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.BigQueryUtils import BigQueryUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.RedisUtils import RedisUtils

logger = logging.getLogger(__name__)


class TrendingSearchTermManager:
    """
    TrendingSearchTermManager Class

    Purpose:
        A utility class for managing the ingestion of search terms into a database.

    """
    bq_dataset = None
    bq_table = None
    cron_configs = None

    @staticmethod
    async def initialize():

        TrendingSearchTermManager.bq_dataset = ConfigurationManagerUtils.config_data.get('trending_search_terms').get('bq_dataset')
        TrendingSearchTermManager.bq_table = ConfigurationManagerUtils.config_data.get('trending_search_terms').get('bq_table')
        cron_configs = ConfigurationManagerUtils.config_data.get('trending_search_terms').get("refresh_interval_cron", {'hour': '5'})

        await TrendingSearchTermManager.load_search_terms_to_redis()
        await SchedulerUtils.add_job(TrendingSearchTermManager.load_search_terms_to_redis, **cron_configs)

    @staticmethod
    async def get_trending_search_terms_from_bq():



        bq_rows = await BigQueryUtils.fetch_bigquery_data(
            ConfigurationManagerUtils.project_name,
            TrendingSearchTermManager.bq_dataset,
            TrendingSearchTermManager.bq_table,
        )

        search_terms = DataFormatUtils.extract_trending_search_terms(bq_rows)

        return search_terms

    @staticmethod
    async def load_search_terms_to_redis():

        search_terms = await TrendingSearchTermManager.get_trending_search_terms_from_bq()
        if search_terms is not None:
            # Update Redis with the refreshed configuration
            await RedisUtils.set_dict_value("trending_search_terms", search_terms)
        else:
            logger.error("Failed to fetch trending search terms from BigQuery. No data to update Redis.")

    @staticmethod
    async def get_trending_search_terms_from_redis():
        try:
            configs = await RedisUtils.get_dict_value("trending_search_terms")
            return configs
        except Exception as e:
            logger.error(f"Error fetching trending_search_terms from redis: {e}")
            return {}


    @staticmethod
    async def get_search_terms_by_store(store, default_value=None):
        try:
            configs = await TrendingSearchTermManager.get_trending_search_terms_from_redis()
            return configs.get(store, default_value)
        except Exception as e:
            logger.error(f"Error fetching store: {store} from redis: {e}")
            return default_value







