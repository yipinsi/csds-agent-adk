"""Simple plugin to log cache hit information."""

import logging
from typing import Optional
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin

logger = logging.getLogger(__name__)


class CacheLoggingPlugin(BasePlugin):
    """Plugin that logs cache hit information to Google Cloud Logging."""

    def __init__(self, cloud_logger):
        """Initialize with Google Cloud Logging logger.

        Args:
            cloud_logger: Google Cloud Logging client logger instance
        """
        super().__init__(name="cache_logging_plugin")
        self.cloud_logger = cloud_logger

    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: LlmResponse
    ) -> Optional[LlmResponse]:
        """Log cache hit info after every model response."""
        if llm_response.usage_metadata:
            cached = llm_response.usage_metadata.cached_content_token_count or 0
            prompt = llm_response.usage_metadata.prompt_token_count or 0
            total = llm_response.usage_metadata.total_token_count or 0

            if cached > 0:
                hit_pct = (cached / prompt) * 100 if prompt > 0 else 0

                # Log to Cloud Logging
                self.cloud_logger.log_struct({
                    "message": "CACHE HIT",
                    "cached_tokens": cached,
                    "prompt_tokens": prompt,
                    "total_tokens": total,
                    "cache_hit_percentage": round(hit_pct, 1),
                    "session_id": callback_context.session.id,
                    "agent_name": callback_context.agent_name
                }, severity="INFO")

                # Log to Python logger (shows in app logs)
                logger.info(
                    f"CACHE HIT: {cached}/{prompt} tokens ({hit_pct:.1f}%) "
                    f"- session: {callback_context.session.id} - agent: {callback_context.agent_name}"
                )

        return None