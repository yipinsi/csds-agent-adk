from pydantic import BaseModel
import requests
from functools import wraps

def controlled(cls):
    instances = {}
    def wrapper(*args, **kwargs):
        if cls not in instances:
            instances[cls] = cls(*args, **kwargs)
        return instances[cls]
    return wrapper

class ClientConfig(BaseModel):
    client_id: str 
    scopes: list[str]
    client_secret: str
    token_url: str
    access_token: str | None = None
    expire_at: int | None = None


def get_token(client_id, client_secret, scope, token_url=None) -> str:
  if token_url is None:
    token_url = "https://identity.service.homedepot.dev/oauth2/v1/token"
  resp = requests.post(
    token_url,
    data={
      "grant_type": "client_credentials",
      "client_id": client_id,
      "client_secret": client_secret,
      "scope": scope,
    },
  )
  resp.raise_for_status()
  return resp.json()["access_token"]


@controlled
class AuthManager:
    def __init__(self):
        self.clients = {}

    def register_client(self, name: str, config: ClientConfig):
        self.clients[name] = config

    def get_client(self, name: str) -> ClientConfig | None:
        return self.clients.get(name)
    

def authenticated(client_name: str):
    manager = AuthManager()
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            client = manager.get_client(client_name)
            if client is None:
                raise ValueError(f"Client '{client_name}' not registered in AuthManager.")
            
            if client.access_token is None:
                print("Fetching new access token...")
                token_data = get_token(
                    client_id=client.client_id,
                    client_secret=client.client_secret,
                    scope=" ".join(client.scopes),
                    token_url=client.token_url
                )
                print(token_data)
                client.access_token = token_data
                # Here you would set expire_at based on token_data if available

            kwargs['access_token'] = client.access_token
            kwargs['auth_headers'] = {"Authorization": f"Bearer {client.access_token}"}
            return func(*args, **kwargs)
        return wrapper
    return decorator