from pydantic import BaseModel, Field
import requests
from functools import wraps
from typing import Callable
import time
import logging

logger = logging.getLogger(__name__)

def controlled(cls):
    instances = {}
    def wrapper(*args, **kwargs):
        if cls not in instances:
            instances[cls] = cls(*args, **kwargs)
        return instances[cls]
    return wrapper

class TokenData(BaseModel):
    access_token: str
    token_type: str
    expires_at: int
    obtained_at: int

class ClientConfig(BaseModel):
    client_id: str | None
    scopes: list[str] = Field(default_factory=list)
    client_secret: str | None
    token_url: str | None
    access_token: TokenData | None = None

TOKEN_REQUEST_TIMEOUT_SECONDS = 10


def _get_token(client_id: str, client_secret: str, scope: str | None, token_url: str | None = None) -> TokenData:
    if not token_url:
        raise ValueError("token_url must be provided to obtain token.")
    if not client_id or not client_secret:
        raise ValueError("client_id and client_secret must be provided to obtain token.")

    scope_value = (scope or "").strip()
    payload = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }
    if scope_value:
        payload["scope"] = scope_value

    try:
        resp = requests.post(
            token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=payload,
            timeout=TOKEN_REQUEST_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else "unknown"
        body = (e.response.text[:500] if e.response is not None else "")
        logger.error("Token endpoint request failed (status=%s, url=%s, response=%s)", status, token_url, body)
        raise RuntimeError(f"Token request failed with status {status}: {body}") from e

    grant = resp.json()
    return TokenData(
        access_token=grant["access_token"],
        token_type=grant["token_type"],
        expires_at=int(time.time() + grant["expires_in"]),
        obtained_at=int(time.time())
    )

@controlled
class AuthManager:
    def __init__(self):
        self.clients = {}

    def register_client(self, name: str, config: ClientConfig):
        self.clients[name] = config

    def get_client(self, name: str) -> ClientConfig | None:
        return self.clients.get(name)
    
AuthConfigFactory = Callable[[], ClientConfig]

def authenticated(client_name: str, config_factory: AuthConfigFactory | None = None):
    manager = AuthManager()
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            try:
                client = manager.get_client(client_name)
                if client is None:
                    if config_factory is not None:
                        # Lazy registration using factory function
                        config = config_factory()
                        manager.register_client(client_name, config)
                        client = manager.get_client(client_name)
                    else:
                        raise ValueError(f"Client '{client_name}' not registered in AuthManager.")

                if client is None:
                    raise ValueError(f"Client '{client_name}' registration failed.")

                if client.access_token is None:
                    logger.info(f"Fetching new access token for client '{client_name}'")
                    token_data = _get_token(
                        client_id=client.client_id,
                        client_secret=client.client_secret,
                        scope=" ".join(client.scopes),
                        token_url=client.token_url
                    )
                    client.access_token = token_data
                elif time.time() >= client.access_token.expires_at - 300: # Refresh token 5 minutes before expiry
                    logger.info(f"Refreshing access token for client '{client_name}'")
                    token_data = _get_token(
                        client_id=client.client_id,
                        client_secret=client.client_secret,
                        scope=" ".join(client.scopes),
                        token_url=client.token_url
                    )
                    client.access_token = token_data

                kwargs['access_token'] = client.access_token
                kwargs['auth_headers'] = {"Authorization": f"Bearer {client.access_token.access_token}"}
                return func(*args, **kwargs)

            except Exception as e:
                # Authentication or configuration error - return error dict instead of raising
                logger.error(f"Authentication error for client '{client_name}': {e}")
                return {
                    "success": False,
                    "error": f"Authentication error: {str(e)}",
                    "message": "Unable to authenticate with the service. Please try again later."
                }
        return wrapper
    return decorator