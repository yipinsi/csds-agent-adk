import asyncio
import time
import logging
from typing import Optional, Dict, Any, ClassVar, List
from datetime import datetime
from pydantic import BaseModel
import os

from com.homedepot.magic_apron_assistant.constants.Constants import (
    VANTAGE_IDENTITY_SERVICE_URL,
    VANTAGE_IDENTITY_MAA_CLIENT_ID,
    VANTAGE_IDENTITY_MAA_SERVICE_NAME,
    CONTENT_TYPE_FORM_URLENCODED,
    CONTENT_TYPE_JSON
)
from com.homedepot.magic_apron_assistant.exceptions.http import ServiceUnavailableError
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient

# Configure logging
logger = logging.getLogger(__name__)


class TokenData(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    expires_at: float
    generated_at: float


class VantageTokenManager:
    """Manage Vantage service tokens which are scope based"""

    # Class variables
    _token_cache: ClassVar[Dict[str, TokenData]] = {}
    _process_lock: ClassVar[Optional[asyncio.Lock]] = None
    _initialized: ClassVar[bool] = False
    _init_lock: ClassVar[asyncio.Lock] = asyncio.Lock()

    # Configuration class variables
    _identity_url: ClassVar[str] = ""
    _client_id: ClassVar[str] = ""
    _client_secret: ClassVar[str] = ""
    _buffer_seconds: ClassVar[int] = 300
    _vantage_services: ClassVar[List[str]] = []

    def __init__(self):
        """Prevent instantiation"""
        raise RuntimeError(
            "VantageTokenManager is a static class and should not be instantiated. Use class methods directly.")

    @classmethod
    async def initialize(cls,
                         identity_url: str = None,
                         client_id: str = None,
                         buffer_seconds: int = 300) -> bool:
        """Initialize the token manager (call once during application startup)

        Returns:
            bool: True if initialization successful, False if no vantage services found
        """
        async with cls._init_lock:
            if cls._initialized:
                logger.info(f"Token manager already initialized for process {os.getpid()}")
                return True

            # Initialize configuration
            cls._identity_url = identity_url or VANTAGE_IDENTITY_SERVICE_URL
            cls._client_id = client_id or VANTAGE_IDENTITY_MAA_CLIENT_ID
            cls._client_secret = ConfigurationManagerUtils.get_service_key(service_name="vantage-identity")
            cls._buffer_seconds = buffer_seconds

            # Check for vantage services before proceeding
            cls._vantage_services = cls._get_vantage_services()
            if not cls._vantage_services:
                logger.warning("No vantage services found in configuration. Token manager will not initialize.")
                return False

            # Initialize process lock
            cls._process_lock = asyncio.Lock()

            # Initialize token cache
            cls._token_cache = {}

            cls._initialized = True
            logger.info(
                f"Token manager initialized for process {os.getpid()} with vantage services: {cls._vantage_services}")
            return True

    @classmethod
    def _get_vantage_services(cls) -> List[str]:
        """Get list of vantage services from ConfigurationManager"""
        try:
            config_data = ConfigurationManagerUtils.get_configuration_details()
            if not config_data:
                logger.warning("No configuration data available")
                return []

            services = config_data.get('services', {})
            vantage_services = []

            for service_name, service_settings in services.items():
                if service_settings.get('is_vantage_svc', False):
                    vantage_services.append(service_name)
                    logger.debug(f"Found vantage service: {service_name}")

            logger.info(f"Found {len(vantage_services)} vantage services: {vantage_services}")
            return vantage_services

        except Exception as e:
            logger.error(f"Failed to get vantage services from configuration: {e}")
            return []

    @classmethod
    def _get_resource_name_from_config(cls, service_name: str) -> Optional[str]:
        """Get resource name from configuration using ConfigurationManagerUtils"""
        try:
            service_settings = ConfigurationManagerUtils.get_service_settings(service_name)
            if service_settings:
                return service_settings.get('resource_name')
            return None
        except Exception as e:
            logger.warning(f"Failed to get resource name for {service_name}: {e}")
            return None

    @classmethod
    def _validate_initialization(cls) -> None:
        """Validate that the token manager is initialized"""
        if not cls._initialized:
            raise RuntimeError("VantageTokenManager not initialized. Call VantageTokenManager.initialize() first.")
        if cls._process_lock is None:
            raise RuntimeError("VantageTokenManager process lock not initialized.")

    @classmethod
    def _validate_service(cls, service_name: str) -> None:
        """Validate that the service is a vantage service"""
        if service_name not in cls._vantage_services:
            raise ValueError(
                f"Service '{service_name}' is not a vantage service or not found in configuration. Available services: {cls._vantage_services}")

    @classmethod
    async def get_token(cls, service_name: str) -> str:
        """Get a valid access token for specific service"""
        cls._validate_initialization()
        cls._validate_service(service_name)
        return await cls._get_valid_token(service_name)

    @classmethod
    async def _generate_token(cls, service_name: str) -> TokenData:
        """Generate new token for specific service"""
        cls._validate_service(service_name)

        # Get resource_name from configuration
        resource_name = cls._get_resource_name_from_config(service_name)
        if not resource_name:
            logger.warning(f"No resource_name found for {service_name}, using service name")
            resource_name = service_name

        scope = f"spiffe://homedepot.com/{resource_name}/.default"
        logger.info(f"Process {os.getpid()}: Generating token for service: {service_name}, scope: {scope}")

        data = {
            'grant_type': 'client_credentials',
            'client_id': cls._client_id,
            'client_secret': cls._client_secret,
            'scope': scope
        }

        headers = {
            'Content-Type': CONTENT_TYPE_FORM_URLENCODED
        }

        try:
            # Use AsyncHttpClient
            response = await AsyncHttpClient.fetch_data(
                url=cls._identity_url,
                payload=data,
                headers=headers,
                timeout=(5.0, 10.0)  # (connect_timeout, read_timeout)
            )

            token_response = response.json()

            if 'access_token' not in token_response:
                raise ValueError("Invalid token response: missing access_token")

            current_time = time.time()
            expires_in = token_response.get('expires_in', 3600)

            token_data = TokenData(
                access_token=token_response['access_token'],
                token_type=token_response.get('token_type', 'Bearer'),
                expires_in=expires_in,
                expires_at=current_time + expires_in - cls._buffer_seconds,
                generated_at=current_time
            )

            # Store in cache by service name
            cls._token_cache[service_name] = token_data

            logger.info(f"Process {os.getpid()}: Token generated for {service_name}")
            return token_data

        except Exception as e:
            logger.error(f"Unexpected error generating token for {service_name}: {e}")
            raise ServiceUnavailableError(message=f"Token generation failed: {str(e)}")

    @classmethod
    def _is_token_expired(cls, token_data: TokenData) -> bool:
        """Check if token is expired"""
        current_time = time.time()
        return current_time >= token_data.expires_at

    @classmethod
    async def _get_valid_token(cls, service_name: str) -> str:
        """Get valid token for specific service"""
        async with cls._process_lock:
            # Check cache for existing token
            token_data = cls._token_cache.get(service_name)

            if token_data and not cls._is_token_expired(token_data):
                logger.debug(f"Process {os.getpid()}: Using cached token for {service_name}")
                return token_data.access_token
            else:
                logger.info(f"Process {os.getpid()}: Token expired or missing for {service_name}, generating new one")
                token_data = await cls._generate_token(service_name)
                return token_data.access_token

    @classmethod
    async def refresh_token(cls, service_name: str) -> TokenData:
        """Force refresh token for specific service"""
        cls._validate_initialization()
        cls._validate_service(service_name)

        async with cls._process_lock:
            # Remove existing token from cache
            cls._token_cache.pop(service_name, None)
            # Generate new token
            return await cls._generate_token(service_name)

    @classmethod
    async def get_authentication_headers(cls, service_name: str) -> Dict[str, str]:
        """
        Get authentication headers for specific vantage service
        Sample Usage using existing AsyncHttpClient:
            headers = await VantageTokenManager.get_authentication_headers("ffa")
            response = await AsyncHttpClient.fetch_data(url, payload, headers=headers)

        For forcibly refreshing the token, and calling vantage apis, use:
            token_data = await VantageTokenManager.refresh_token("ffa") # returns TokenData which is also cached prior to return
            headers = await VantageTokenManager.get_authentication_headers("ffa")
            response = await AsyncHttpClient.fetch_data(url, payload, headers=headers)


        """
        token = await cls.get_token(service_name)
        return {
            'Authorization': f'Bearer {token}',
            # X-Goog-Authenticated... header used by FFA for call metrics
            'X-Goog-Authenticated-User-Email': f'{VANTAGE_IDENTITY_MAA_SERVICE_NAME}',
            'Content-Type': CONTENT_TYPE_JSON
        }

    @classmethod
    async def get_info(cls, service_name: str) -> Optional[Dict[str, Any]]:
        """Get token information for specific service"""
        if not cls._initialized:
            return None

        cls._validate_service(service_name)

        token_data = cls._token_cache.get(service_name)
        if not token_data:
            return {
                'current_process_id': os.getpid(),
                'service_name': service_name,
                'status': 'no_token_cached',
                'is_initialized': cls._initialized
            }

        current_time = time.time()
        return {
            'current_process_id': os.getpid(),
            'service_name': service_name,
            'token_type': token_data.token_type,
            'expires_in': token_data.expires_in,
            'is_expired': cls._is_token_expired(token_data),
            'expires_at': datetime.fromtimestamp(token_data.expires_at).isoformat(),
            'generated_at': datetime.fromtimestamp(token_data.generated_at).isoformat(),
            'time_until_expiry': max(0, int(token_data.expires_at - current_time)),
            'is_initialized': cls._initialized
        }

    @classmethod
    async def cleanup(cls) -> None:
        """Cleanup token cache and reset state"""
        async with cls._init_lock:
            if not cls._initialized:
                logger.warning("VantageTokenManager not initialized - nothing to cleanup")
                return

            cache_size = len(cls._token_cache)
            cls._token_cache.clear()

            # Reset state
            cls._initialized = False
            cls._process_lock = None
            cls._vantage_services = []

            logger.info(f"Process {os.getpid()}: Token manager cleaned up ({cache_size} tokens removed)")

    @classmethod
    def is_initialized(cls) -> bool:
        """Check if token manager is initialized"""
        return cls._initialized



