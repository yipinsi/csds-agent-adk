"""Simple plugin to log cache hit information."""

import logging
from typing import Optional
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin

logger = logging.getLogger(__name__)


class CacheLoggingPlugin(BasePlugin):
    """Plugin that logs cache hit information."""

    def __init__(self):
        super().__init__(name="cache_logging_plugin")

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
                logger.info(
                    "CACHE HIT | cached=%d prompt=%d total=%d hit_pct=%.1f session=%s agent=%s",
                    cached, prompt, total, hit_pct,
                    callback_context.session.id,
                    callback_context.agent_name,
                )

        return None
