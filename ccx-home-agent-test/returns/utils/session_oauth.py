import time
import logging
import requests
from typing import Optional

from returns.config import CLIENT_ID, CLIENT_SECRET, SCOPE, IDENTITY_SERVICE



from returns.utils.session_store import get_session_store

logger = logging.getLogger(__name__)

# constants
REFRESH_BUFFER_SECONDS = 60       # refresh ~1 minute before expiry
REQUEST_TIMEOUT_SECONDS = 10
OAUTH_SLOT = "oauth"              # where we stash token inside session state


def get_session_access_token(
    session,
    *,
    client_id: str = CLIENT_ID,
    client_secret: str = CLIENT_SECRET,
    scope: Optional[str] = SCOPE,
    identity_service: str = IDENTITY_SERVICE,
    namespace: str = "_returns",   # namespace inside session.state
) -> str:
    """
    Get a bearer token cached in THIS session only.
    - First call fetches token from IdP
    - Subsequent calls reuse until ~60s before expiry
    - Stored under session.state[namespace]['oauth']
    """
    store = get_session_store(session, namespace)
    oauth = store.setdefault(OAUTH_SLOT, {})

    key = f"{identity_service}|{client_id}|{scope or ''}"
    now = time.time()

    cached = oauth.get(key)
    if cached and cached.get("expires_at", 0) > now + REFRESH_BUFFER_SECONDS:
        logger.debug("Using session-cached OAuth token")
        return cached["access_token"]

    # fetch fresh token
    logger.info("Fetching new OAuth token (session-scoped)")
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    data = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }
    if scope:
        data["scope"] = scope

    resp = requests.post(identity_service, headers=headers, data=data, timeout=REQUEST_TIMEOUT_SECONDS)
    resp.raise_for_status()
    payload = resp.json()

    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"OAuth response missing access_token: {payload}")

    expires_in = float(payload.get("expires_in", 3599))  # default ~1h
    oauth[key] = {"access_token": token, "expires_at": now + expires_in}

    logger.info("New token cached in session; expires in %s seconds", int(expires_in))
    return token


def clear_session_token_cache(session, namespace: str = "_returns") -> None:
    """Clear cached token for this session (namespace only)."""
    store = get_session_store(session, namespace)
    if OAUTH_SLOT in store:
        store[OAUTH_SLOT].clear()
        logger.info("Session OAuth cache cleared")
