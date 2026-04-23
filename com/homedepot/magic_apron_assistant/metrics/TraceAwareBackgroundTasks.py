from fastapi import BackgroundTasks
from opentelemetry import trace
from opentelemetry import context as otel_context
import functools


class TraceAwareBackgroundTasks(BackgroundTasks):
    """
    Extended BackgroundTasks that automatically propagates trace context.
    Drop-in replacement for FastAPI's BackgroundTasks.
    """

    def add_task(self, func, *args, **kwargs):
        # Capture current context at the time of adding the task
        current_context = otel_context.get_current()

        # Create a wrapper that restores context
        @functools.wraps(func)
        async def wrapped_func(*args, **kwargs):
            # Attach the captured context
            token = otel_context.attach(current_context)
            try:
                # Now any spans created inside func will be children of the original span
                return await func(*args, **kwargs)
            finally:
                otel_context.detach(token)

        # Add the wrapped function instead
        super().add_task(wrapped_func, *args, **kwargs)