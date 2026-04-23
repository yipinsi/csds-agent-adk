import asyncio
import logging

from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils

logger = logging.getLogger(__name__)

class AsyncUtilsTasks:
    """Utility class for managing asyncio tasks efficiently."""

    @staticmethod
    def run_async_task(coroutine):
        """Creates an asyncio task and returns it for execution."""
        return asyncio.create_task(coroutine)

    @staticmethod
    async def run_async_tasks(tasks):
        """Runs multiple async tasks concurrently using asyncio.gather, ensuring exception handling."""
        if not tasks:
            return []
        try:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            return results
        except Exception as e:
            logger.exception(ExceptionHandlingUtils.format_traceback(e, "Error while running async tasks:"))
            return []

    @staticmethod
    def run_async_task_sync(func, *args):
        """Runs a synchronous function inside a thread using asyncio.to_thread."""
        return asyncio.to_thread(func, *args)