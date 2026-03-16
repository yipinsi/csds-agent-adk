"""
Session-scoped key/value storage (namespaced).

Use this module to store data for the lifetime of the current session.

This utility is just for development purposes, Should not be used in production.
"""

from typing import Any, MutableMapping, Optional

DEFAULT_NAMESPACE = "_returns"


def _get_container(session_like: Any) -> MutableMapping:
    """
    Get the top-level mapping container for the session-like object.
    """
    if hasattr(session_like, "state"):
        return session_like.state
    if hasattr(session_like, "memory"):
        return session_like.memory
    if not hasattr(session_like, "_store"):
        session_like._store = {}  # Create a private store for local tests
    return session_like._store


def get_session_store(session_like: Any, namespace: str = DEFAULT_NAMESPACE) -> MutableMapping:
    """
    Get or create a dict-like store for the given namespace in the session.
    """
    container = _get_container(session_like)



    if namespace not in container:
        container[namespace] = {}
    return container[namespace]


def set_value(session_like: Any, key: str, value: Any, namespace: str = DEFAULT_NAMESPACE) -> None:
    """Store a value in the session namespace."""
    get_session_store(session_like, namespace)[key] = value


def get_value(session_like: Any, key: str, default: Optional[Any] = None, namespace: str = DEFAULT_NAMESPACE) -> Any:
    """Retrieve a value from the session namespace."""
    return get_session_store(session_like, namespace).get(key, default)


def pop_value(session_like: Any, key: str, default: Optional[Any] = None, namespace: str = DEFAULT_NAMESPACE) -> Any:
    """Remove and return a value from the session namespace."""
    return get_session_store(session_like, namespace).pop(key, default)


def clear_session_namespace(session_like: Any, namespace: str = DEFAULT_NAMESPACE) -> None:
    """Clear all values in the session namespace."""
    get_session_store(session_like, namespace).clear()