import asyncio
import logging
import weakref
from typing import Set, Callable, Any

logger = logging.getLogger(__name__)


class AsyncTaskManager:
    """
    Utility class to manage asyncio background tasks and ensure proper cleanup.
    """

    # Use a WeakSet to track active tasks without preventing garbage collection
    _active_tasks: Set[asyncio.Task] = weakref.WeakSet()

    @classmethod
    def create_task(cls, coro) -> asyncio.Task:
        """
        Create a background task and track it for cleanup.

        Args:
            coro: The coroutine to run as a task

        Returns:
            The created asyncio.Task
        """
        task = asyncio.create_task(coro)
        cls._active_tasks.add(task)
        return task

    @classmethod
    async def cancel_all_tasks(cls) -> None:
        """
        Cancel all tracked background tasks.
        Should be called during application shutdown.
        """
        # Get a list of tasks (not the WeakSet, as it could change during iteration)
        tasks = list(cls._active_tasks)
        if not tasks:
            logger.info("No background tasks to cancel")
            return

        logger.info(f"Cancelling {len(tasks)} background tasks...")

        # Cancel all tasks
        for task in tasks:
            if not task.done():
                task.cancel()

        # Wait for all tasks to complete with cancellation
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("All background tasks have been cancelled")

    @classmethod
    def get_task_count(cls) -> int:
        """
        Get the current number of tracked tasks.

        Returns:
            The number of active tasks
        """
        return len(cls._active_tasks)

    @classmethod
    def run_background(cls, func: Callable, *args: Any, **kwargs: Any) -> asyncio.Task:
        """
        Run a function (coroutine or regular) in the background.
        Handles exceptions internally.

        Args:
            func: The function to run
            *args: Arguments to pass to the function
            **kwargs: Keyword arguments to pass to the function

        Returns:
            The created asyncio.Task
        """

        async def _safe_run():
            try:
                if asyncio.iscoroutinefunction(func):
                    await func(*args, **kwargs)
                else:
                    func(*args, **kwargs)
            except asyncio.CancelledError:
                # This is expected during shutdown, ignore
                pass
            except Exception as e:
                # Log error but don't propagate
                logger.error(f"Error in background task {func.__name__}: {str(e)}")

        return cls.create_task(_safe_run())