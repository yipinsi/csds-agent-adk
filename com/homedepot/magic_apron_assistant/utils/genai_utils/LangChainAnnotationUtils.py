import asyncio
from functools import wraps
from langchain.tools import StructuredTool


def structured_tool_custom_async(description=None, return_direct=False):
    """
        A decorator factory for creating async decorators with structured tool metadata.
        This approach makes it easy to register async functions as LangChain tools
        while keeping them usable as normal async functions.

        Args:
            description (str, optional): A description for the decorated function. Defaults to None.
            return_direct (bool, optional): Whether to return the result directly. Defaults to False.

        Returns:
            function: A decorator that wraps an async function with additional metadata.

        Raises:
            TypeError: If the decorated function is not an async coroutine.
    """
    def decorator(coroutine):
        if not asyncio.iscoroutinefunction(coroutine):
            raise TypeError(f"Function {coroutine.__name__} must be an async coroutine.")

        @wraps(coroutine)
        async def wrapper(*args, **kwargs):
            return await coroutine(*args, **kwargs)

        description_int = description or coroutine.__doc__ or "No description provided."

        wrapper.tool = StructuredTool.from_function(
            coroutine=coroutine,
            description=description_int,
            return_direct=return_direct
        )
        return wrapper
    return decorator