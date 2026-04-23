import asyncio
import json
import logging
import time
from com.homedepot.magic_apron_assistant.utils.database_utils.CloudStorageUtils import CloudStorageUtils
from com.homedepot.magic_apron_assistant.utils.database_utils.RedisUtils import RedisUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.SchedulerUtils import SchedulerUtils

logger = logging.getLogger(__name__)


class StaticQuestionsManager:
    """
    Manager for fetching and caching static Initial Suggested Questions (ISQs) from GCS.
    Implements cron-based refresh similar to RehubConfigOrchestrator.
    Includes hardcoded fallback questions for when GCS and Redis are unavailable.
    """

    # Cache keys for Redis
    STATIC_QUESTIONS_CACHE_KEY = "static_questions_cache"
    STATIC_QUESTIONS_LAST_REFRESHED_KEY = "static_questions_last_refreshed"
    
    # Default GCS configuration blob path
    DEFAULT_GCS_BLOB_PATH = "app-data/static-questions.json"
    
    # Cache TTL in seconds (default 24 hours)
    DEFAULT_CACHE_TTL = 86400

    # Hardcoded fallback questions for when GCS and Redis are unavailable
    FALLBACK_QUESTIONS = {
        "general_questions": [
            "What are trending home improvement projects for 2025?",
            "How can I make my home more energy efficient?",
            "Which BBQ grills are best for small patios?"
        ],
        "pip_questions": [
            "What is the warranty on this item?",
            "What are the delivery options for this item?",
            "What do I need to know before using it?"
        ]
    }

    lock = asyncio.Lock()

    @staticmethod
    async def initialize():
        """
        Loads static ISQ questions from GCS at application startup and sets up periodic refresh.
        This decouples question loading from incoming requests.
        """
        try:
            logger.info("Loading static ISQ questions on startup")
            
            # Fetch questions from GCS and cache them
            questions_data = await StaticQuestionsManager.fetch_from_gcs()
            
            if questions_data:
                # Store in Redis
                await RedisUtils.set_dict_value(StaticQuestionsManager.STATIC_QUESTIONS_CACHE_KEY, questions_data)
                await RedisUtils.set_value(
                    StaticQuestionsManager.STATIC_QUESTIONS_LAST_REFRESHED_KEY,
                    time.strftime('%Y-%m-%d %H:%M:%S %Z', time.localtime(time.time()))
                )
                logger.info(f"Static ISQ questions loaded successfully: "
                           f"{len(questions_data.get('general_questions', []))} general, "
                           f"{len(questions_data.get('pip_questions', []))} PIP questions")
            else:
                logger.warning("No static ISQ questions data available at startup")
            
            # Schedule periodic refresh (default: every 30 minutes)
            refresh_interval_cron = ConfigurationManagerUtils.config_data.get(
                'static_questions', {}
            ).get('refresh_interval_cron', {'minute': '*/30'})
            
            await SchedulerUtils.add_job(
                StaticQuestionsManager.refresh_static_questions,
                **refresh_interval_cron
            )
            logger.info(f"Static ISQ refresh job scheduled with interval: {refresh_interval_cron}")
            
        except Exception as e:
            logger.error(f"Error loading static ISQ questions on startup: {e}", exc_info=True)

    @staticmethod
    def get_gcs_config():
        """
        Retrieve GCS configuration for static questions from ConfigurationManagerUtils.
        
        Returns:
            dict: Configuration dictionary with 'bucket', 'blob_path', and optional 'cache_ttl'
        """
        try:
            static_questions_config = ConfigurationManagerUtils.config_data.get('static_questions', {})
            
            if not static_questions_config.get('gcs_bucket'):
                config_service_data = ConfigurationManagerUtils.config_data.get('config_service', {})
                default_bucket = config_service_data.get('gcs_bucket', 'hd-srch-dev-magic-apron-assistant')
            else:
                default_bucket = static_questions_config.get('gcs_bucket')
            
            return {
                'bucket': static_questions_config.get('gcs_bucket', default_bucket),
                'blob_path': static_questions_config.get('gcs_blob_path', StaticQuestionsManager.DEFAULT_GCS_BLOB_PATH),
                'cache_ttl': static_questions_config.get('cache_ttl', StaticQuestionsManager.DEFAULT_CACHE_TTL),
            }
        except Exception as e:
            logger.warning(f"Error reading static questions config: {e}. Using defaults from config_service.")
            default_bucket = ConfigurationManagerUtils.config_data.get('config_service', {}).get('gcs_bucket', 'hd-srch-dev-magic-apron-assistant')
          
            return {
                'bucket': default_bucket,
                'blob_path': StaticQuestionsManager.DEFAULT_GCS_BLOB_PATH,
                'cache_ttl': StaticQuestionsManager.DEFAULT_CACHE_TTL,
            }

    @staticmethod
    async def get_static_questions():
        """
        Retrieve static questions from Redis cache.
        Questions should already be loaded by initialize() at startup.
        Falls back to hardcoded FALLBACK_QUESTIONS if Redis/GCP is unavailable.
        
        Returns:
            dict: Dictionary with 'general_questions' and 'pip_questions' lists
        """
        try:
            # Get from Redis cache (should already be loaded at startup)
            cached_questions = await RedisUtils.get_dict_value(StaticQuestionsManager.STATIC_QUESTIONS_CACHE_KEY)
            
            if cached_questions:
                logger.debug("Static questions retrieved from cache")
                return cached_questions
            
            # Fallback: if cache is empty (shouldn't happen after startup), use hardcoded fallback
            logger.warning("Static questions not in cache - using hardcoded fallback questions")
            return StaticQuestionsManager.FALLBACK_QUESTIONS
        
        except Exception as e:
            logger.error(f"Error retrieving static questions from Redis: {e}. Using hardcoded fallback questions", exc_info=True)
            return StaticQuestionsManager.FALLBACK_QUESTIONS

    @staticmethod
    async def fetch_from_gcs():
        """
        Fetch static questions directly from GCS bucket.
        
        Returns:
            dict: Parsed JSON content from GCS, or empty dict on failure
        """
        try:
            config = StaticQuestionsManager.get_gcs_config()
            bucket = config['bucket']
            blob_path = config['blob_path']
            
            logger.info(f"Fetching static questions from GCS: gs://{bucket}/{blob_path}")
            
            # Use CloudStorageUtils to read directly from GCS
            content = CloudStorageUtils.read_blob_as_string(bucket, blob_path)
            questions_data = json.loads(content)
            
            # Extract content from the response structure
            questions = questions_data.get('content', {})
            
            logger.info(f"Successfully loaded static questions with "
                       f"{len(questions.get('general_questions', []))} general and "
                       f"{len(questions.get('pip_questions', []))} PIP questions")
            
            return questions
        
        except Exception as e:
            logger.error(f"Error fetching static questions from GCS: {e}")
            return {}

    @staticmethod
    async def refresh_static_questions():
        """
        Refresh static questions from GCS and update Redis cache.
        Called by scheduler at regular intervals.
        Follows the same pattern as RehubConfigOrchestrator.refresh_and_sync_configs()
        """
        try:
            logger.info("Refreshing static ISQ questions from GCS")
            
            # Fetch fresh data from GCS
            refreshed_questions = await StaticQuestionsManager.fetch_from_gcs()
            
            if refreshed_questions:
                # Update Redis with the refreshed questions
                await RedisUtils.set_dict_value(
                    StaticQuestionsManager.STATIC_QUESTIONS_CACHE_KEY,
                    refreshed_questions
                )
                await RedisUtils.set_value(
                    StaticQuestionsManager.STATIC_QUESTIONS_LAST_REFRESHED_KEY,
                    time.strftime('%Y-%m-%d %H:%M:%S %Z', time.localtime(time.time()))
                )
                
                logger.info(f"Static ISQ questions refreshed successfully: "
                           f"{len(refreshed_questions.get('general_questions', []))} general, "
                           f"{len(refreshed_questions.get('pip_questions', []))} PIP questions")
            else:
                logger.warning("No refreshed static ISQ questions available")
        
        except Exception as e:
            logger.error(f"Error during static ISQ questions refresh: {e}", exc_info=True)

    @staticmethod
    def fisher_yates_shuffle(items, count=3):
        """
        Perform Fisher-Yates shuffle to randomize a list and return specified count.
        
        Args:
            items (list): List of items to shuffle
            count (int): Number of items to return (default: 3)
        
        Returns:
            list: Randomized selection of items (up to 'count' items)
        """
        import random
        
        if not items:
            return []
        
        # Ensure count doesn't exceed list length
        count = min(count, len(items))
        
        # Create a copy to avoid modifying original
        shuffled = items.copy()
        
        # Fisher-Yates shuffle
        for i in range(len(shuffled) - 1, len(shuffled) - count - 1, -1):
            j = random.randint(0, i)
            shuffled[i], shuffled[j] = shuffled[j], shuffled[i]
        
        # Return last 'count' items (which are the randomly selected ones)
        return shuffled[-count:] if count > 0 else []

    @staticmethod
    async def get_randomized_questions(context_type="general", count=3):
        """
        Get randomized questions for a specific context.
        Falls back to hardcoded questions if cache is unavailable.
        
        Args:
            context_type (str): Type of questions - "general" or "pip" (default: "general")
            count (int): Number of questions to return (default: 3)
        
        Returns:
            list: Randomized selection of questions (or top N from fallback if using hardcoded questions)
        """
        try:
            # Determine question category based on context type
            is_pip = context_type.lower() in ["pip", "product"]
            category = "PIP" if is_pip else "general"
            question_key = 'pip_questions' if is_pip else 'general_questions'
            
            # Get questions from cache or fallback
            questions_data = await StaticQuestionsManager.get_static_questions()
            using_fallback = questions_data is StaticQuestionsManager.FALLBACK_QUESTIONS
            
            # Extract questions for the requested category
            questions = questions_data.get(question_key, [])
            
            if not questions:
                logger.warning(f"No {category} questions available")
                return []
            
            if using_fallback:
                result = questions[:count]
                logger.info(f"Returned top {len(result)} {category} questions from FALLBACK")
            else:
                result = StaticQuestionsManager.fisher_yates_shuffle(questions, count)
                logger.info(f"Returned {len(result)} randomized {category} questions")
            
            return result
        
        except Exception as e:
            logger.error(f"Error getting randomized questions: {e}. Using fallback", exc_info=True)
            
            # fallback: return prioritized questions directly
            is_pip = context_type.lower() in ["pip", "product"]
            question_key = 'pip_questions' if is_pip else 'general_questions'
            questions = StaticQuestionsManager.FALLBACK_QUESTIONS.get(question_key, [])
            result = questions[:count]
            
            logger.info(f"Returned {len(result)} questions from emergency fallback (not randomized)")
            return result
