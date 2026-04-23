import time
import logging
import requests
import os
from typing import Optional

logger = logging.getLogger(__name__)

# Constants
REFRESH_BUFFER_SECONDS = 60       # refresh ~1 minute before expiry
REQUEST_TIMEOUT_SECONDS = 10
OAUTH_SLOT = "returns_oauth"       # where we stash token inside session state

# Load from environment
RETURNS_CLIENT_ID = os.getenv("RETURNS_CLIENT_ID")
RETURNS_CLIENT_SECRET = os.getenv("RETURNS_CLIENT_SECRET")
RETURNS_SCOPE = os.getenv("RETURNS_SCOPE")
RETURNS_IDENTITY_SERVICE = os.getenv("RETURNS_IDENTITY_SERVICE")
RETURNS_COOKIE = os.getenv("RETURNS_COOKIE")


def get_returns_access_token(
    session,
    *,
    client_id: str = None,
    client_secret: str = None,
    scope: Optional[str] = None,
    identity_service: str = None,
) -> str:
    """
    Get a bearer token cached in THIS session only for Returns API.
    - First call fetches token from IdP
    - Subsequent calls reuse until ~60s before expiry
    - Stored under session.state['returns_oauth']

    Args:
        session: ToolContext or session-like object
        client_id: OAuth client ID (defaults to env var RETURNS_CLIENT_ID)
        client_secret: OAuth client secret (defaults to env var RETURNS_CLIENT_SECRET)
        scope: OAuth scope (defaults to env var RETURNS_SCOPE)
        identity_service: IdP URL (defaults to env var RETURNS_IDENTITY_SERVICE)

    Returns:
        Bearer access token string
    """
    # Use defaults from environment if not provided
    client_id = client_id or RETURNS_CLIENT_ID
    client_secret = client_secret or RETURNS_CLIENT_SECRET
    scope = scope or RETURNS_SCOPE
    identity_service = identity_service or RETURNS_IDENTITY_SERVICE

    if not all([client_id, client_secret, identity_service]):
        raise RuntimeError(
            "Missing Returns API OAuth configuration. Ensure RETURNS_CLIENT_ID, "
            "RETURNS_CLIENT_SECRET, and RETURNS_IDENTITY_SERVICE are set in environment."
        )

    # ADK-compliant state access pattern
    # Get current oauth cache (or empty dict if doesn't exist)
    oauth = session.state.get(OAUTH_SLOT, {})

    key = f"{identity_service}|{client_id}|{scope or ''}"
    now = time.time()

    cached = oauth.get(key)
    if cached and cached.get("expires_at", 0) > now + REFRESH_BUFFER_SECONDS:
        logger.debug("Using session-cached Returns API OAuth token")
        return cached["access_token"]

    # Fetch fresh token
    logger.info("Fetching new Returns API OAuth token (session-scoped)")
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

    logger.info("New Returns API token cached in session; expires in %s seconds", int(expires_in))
    return token


def get_returns_cookie() -> str:
    """Get the Returns API cookie from environment.

    Returns:
        Cookie string for Returns API requests
    """
    cookie = RETURNS_COOKIE
    if not cookie:
        raise RuntimeError(
            "Missing RETURNS_COOKIE environment variable. "
            "This is required for Returns API authentication."
        )
    return cookie


def clear_returns_token_cache(session) -> None:
    """Clear cached Returns API token for this session."""
    # ADK-compliant: Check if key exists, then delete it
    if OAUTH_SLOT in session.state:
        # Create new dict without the oauth slot to trigger stateDelta
        oauth = session.state.get(OAUTH_SLOT)
        if oauth:
            session.state[OAUTH_SLOT] = {}  # Clear by setting to empty dict
            logger.info("Session Returns API OAuth cache cleared")
