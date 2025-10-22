"""Session-scoped OAuth token management for Order View API.

This module provides OAuth token caching at the session level for Order View API calls.
Tokens are cached in ToolContext.state to avoid repeated IdP calls.
"""

import time
import logging
import requests
import os
from typing import Optional

logger = logging.getLogger(__name__)

# Constants
REFRESH_BUFFER_SECONDS = 60       # refresh ~1 minute before expiry
REQUEST_TIMEOUT_SECONDS = 10
OAUTH_SLOT = "orderview_oauth"     # where we stash token inside session state

# Load from environment (hardcoded values based on get_orderview_details.sh)
ORDERVIEW_CLIENT_ID = os.getenv("ORDERVIEW_CLIENT_ID", "spiffe://homedepot.dev/ccx-home-melody-arc-poc")
ORDERVIEW_CLIENT_SECRET = os.getenv("ORDERVIEW_CLIENT_SECRET", "QSZ8Q~eINR6RUln~nvvgKiuAWuuNYVdVRnlk_c_9")
ORDERVIEW_SCOPE = os.getenv("ORDERVIEW_SCOPE", "spiffe://homedepot.dev/home-orderview-api/.default")
ORDERVIEW_IDENTITY_SERVICE = os.getenv(
    "ORDERVIEW_IDENTITY_SERVICE",
    "https://identity.service.homedepot.dev/oauth2/v1/token"
)
ORDERVIEW_COOKIE = os.getenv("ORDERVIEW_COOKIE", "x-thd-identity=testuser")


def get_orderview_access_token(
    session,
    *,
    client_id: str = None,
    client_secret: str = None,
    scope: Optional[str] = None,
    identity_service: str = None,
) -> str:
    """
    Get a bearer token cached in THIS session only for Order View API.
    - First call fetches token from IdP
    - Subsequent calls reuse until ~60s before expiry
    - Stored under session.state['orderview_oauth']

    Args:
        session: ToolContext or session-like object
        client_id: OAuth client ID (defaults to env var ORDERVIEW_CLIENT_ID)
        client_secret: OAuth client secret (defaults to env var ORDERVIEW_CLIENT_SECRET)
        scope: OAuth scope (defaults to env var ORDERVIEW_SCOPE)
        identity_service: IdP URL (defaults to env var ORDERVIEW_IDENTITY_SERVICE)

    Returns:
        Bearer access token string
    """
    # Use defaults from environment if not provided
    client_id = client_id or ORDERVIEW_CLIENT_ID
    client_secret = client_secret or ORDERVIEW_CLIENT_SECRET
    scope = scope or ORDERVIEW_SCOPE
    identity_service = identity_service or ORDERVIEW_IDENTITY_SERVICE

    if not all([client_id, client_secret, identity_service]):
        raise RuntimeError(
            "Missing Order View API OAuth configuration. Ensure ORDERVIEW_CLIENT_ID, "
            "ORDERVIEW_CLIENT_SECRET, and ORDERVIEW_IDENTITY_SERVICE are set in environment."
        )

    # ADK-compliant state access pattern
    # Get current oauth cache (or empty dict if doesn't exist)
    oauth = session.state.get(OAUTH_SLOT, {})

    key = f"{identity_service}|{client_id}|{scope or ''}"
    now = time.time()

    cached = oauth.get(key)
    if cached and cached.get("expires_at", 0) > now + REFRESH_BUFFER_SECONDS:
        logger.debug("Using session-cached Order View API OAuth token")
        return cached["access_token"]

    # Fetch fresh token
    logger.info("Fetching new Order View API OAuth token (session-scoped)")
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

    # ADK-compliant: Create NEW dict to trigger stateDelta
    new_oauth = dict(oauth)
    new_oauth[key] = {"access_token": token, "expires_at": now + expires_in}
    session.state[OAUTH_SLOT] = new_oauth

    logger.info("New Order View API token cached in session; expires in %s seconds", int(expires_in))
    return token


def get_orderview_cookie() -> str:
    """Get the Order View API cookie from environment.

    Returns:
        Cookie string for Order View API requests
    """
    cookie = ORDERVIEW_COOKIE
    if not cookie:
        raise RuntimeError(
            "Missing ORDERVIEW_COOKIE environment variable. "
            "This is required for Order View API authentication."
        )
    return cookie


def clear_orderview_token_cache(session) -> None:
    """Clear cached Order View API token for this session."""
    # ADK-compliant: Check if key exists, then delete it
    if OAUTH_SLOT in session.state:
        # Create new dict without the oauth slot to trigger stateDelta
        oauth = session.state.get(OAUTH_SLOT)
        if oauth:
            session.state[OAUTH_SLOT] = {}  # Clear by setting to empty dict
            logger.info("Session Order View API OAuth cache cleared")
