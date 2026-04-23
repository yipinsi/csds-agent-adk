import asyncio
import json
import logging
import os
import ssl
from asyncio import iscoroutinefunction

import aiohttp
from aiohttp import ClientConnectorCertificateError, ClientError, ClientConnectorError

# Add OpenTelemetry imports
from opentelemetry import trace

from com.homedepot.magic_apron_assistant.constants.Constants import CONTENT_TYPE_FORM_URLENCODED
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.utils.audit_utils.AuditMetricsCaptureUtils import AuditMetricsCaptureUtils

logger = logging.getLogger(__name__)

# Define a semaphore to limit concurrent requests (e.g., 50 at a time)
SEMAPHORE_LIMIT = 50
semaphore = asyncio.Semaphore(SEMAPHORE_LIMIT)

class AsyncHttpResponse:
    """Wrapper to provide a requests-like response object."""

    def __init__(self, response: aiohttp.ClientResponse, content):
        self._response = response
        self.status_code = response.status  # Mimics requests.status_code
        self.headers = dict(response.headers)
        self.url = str(response.url)
        self.reason = response.reason
        self.content = content  # Store raw response content

    def text(self):
        """Return response body as text (like requests.text)."""
        return self.content.decode() if isinstance(self.content, bytes) else str(self.content)

    def json(self):
        """Parse and return JSON response (like requests.json())."""
        try:
            return json.loads(self.text())
        except Exception:
            return None  # Handle cases where response is not JSON

    def __repr__(self):
        return f"<AsyncHttpResponse [status={self.status_code}]>"

class AsyncHttpClient:

    ssl_context = None
    session = None
    timeout = None
    connector = None
    _lock = asyncio.Lock()  # Prevent race conditions

    @staticmethod
    def initialize_ssl(cabundle_path=None):
        """
        Initializes an SSL context using:
        - A custom CA bundle file (if provided)
        - The REQUESTS_CA_BUNDLE environment variable (if set)
        - System defaults if neither is available
        """

        def load_pem_into_memory(pem_path):
            """Helper function to read a PEM file into memory."""
            try:
                with open(pem_path, "r") as pem_file:
                    return pem_file.read()
            except Exception as e:
                logger.error(f"Failed to read CA bundle from {pem_path}: {e}")
                return None

        # Determine which PEM source to use
        pem_source = cabundle_path or os.environ.get("REQUESTS_CA_BUNDLE")

        if pem_source:
            ssl_context = ssl.create_default_context(cafile=pem_source)
            AsyncHttpClient.ssl_context = ssl_context
            logger.info(f"Custom CA certificates bundle loaded from: {pem_source}")
            return

        logger.warning(f"Falling back to default CA certificates due to failure reading: {pem_source}")

        # Default system CA certificates
        AsyncHttpClient.ssl_context = ssl.create_default_context()
        logger.info("Using default system CA certificates bundle.")

    @staticmethod
    async def initialize_session():
        if AsyncHttpClient.session is None:
            async with AsyncHttpClient._lock:  # Ensure only one task initializes session
                if AsyncHttpClient.session is None:  # Double-check inside the lock
                    AsyncHttpClient.timeout = aiohttp.ClientTimeout(total=15, # absolute maximum timeout for the entire request
                                                                    connect=3, # maximum time to establish a connection with the server
                                                                    sock_connect=3, # maximum time to establish a socket connection
                                                                    sock_read=10 # maximum time to wait for data after sending a request
                                                                    )  # Set a timeout to prevent long waits

                    AsyncHttpClient.connector = aiohttp.TCPConnector(
                        limit=300,  # Increase total concurrent connections
                        limit_per_host=150,  # Avoid overloading a single API
                        keepalive_timeout=30,  # Keep connections open for reuse
                        ssl=AsyncHttpClient.ssl_context
                    )
                    AsyncHttpClient.session = aiohttp.ClientSession(connector=AsyncHttpClient.connector,
                                                                    timeout=AsyncHttpClient.timeout)

    @staticmethod
    async def close_session():
        if AsyncHttpClient.session is not None:
            await AsyncHttpClient.session.close()
            AsyncHttpClient.session = None

    @staticmethod
    async def fetch_data(url, payload, headers, verify=True, timeout=None):
        await AsyncHttpClient.initialize_session()

        async with semaphore:  # Limit concurrency
            start_time = asyncio.get_event_loop().time()  # Capture start time
            status_code = None
            response_content = None
            try:
                if isinstance(timeout, tuple):
                    request_timeout = aiohttp.ClientTimeout(*timeout)
                elif isinstance(timeout, dict):
                    request_timeout = aiohttp.ClientTimeout(**timeout)
                else:
                    request_timeout = AsyncHttpClient.timeout

                # Determine content type and format payload accordingly
                content_type = headers.get('Content-Type', '').lower()

                if CONTENT_TYPE_FORM_URLENCODED in content_type:
                    # Send as form data for OAuth2 token requests
                    async with AsyncHttpClient.session.post(url, data=payload, headers=headers,
                                                            timeout=request_timeout) as response:
                        status_code = response.status
                        response.raise_for_status()  # Raise exception for HTTP errors
                        content = await response.read()
                        response_content = content
                else:
                    # Send as JSON (existing behavior)
                    async with AsyncHttpClient.session.post(url, json=payload, headers=headers,
                                                            timeout=request_timeout) as response:
                        status_code = response.status
                        response.raise_for_status()  # Raise exception for HTTP errors
                        content = await response.read()
                        response_content = content

                duration = asyncio.get_event_loop().time() - start_time  # Calculate request duration
                logger.info(f"AsyncHttpClient|Request to {url} took {duration:.3f} seconds")
                return AsyncHttpResponse(response, content)
            except (ClientConnectorCertificateError, ClientConnectorError, ClientError) as e:
                logger.error(f"AsyncHttpClient|Connection error for {url}: {e}")
                raise  # Re-raise the exception to be caught by the decorator
            finally:
                # Capture HTTP call metrics for audit logging (always executed)
                duration = asyncio.get_event_loop().time() - start_time
                latency_ms = duration * 1000  # Convert to milliseconds
                AuditMetricsCaptureUtils.capture_http_call_metric(
                    url=url,
                    method="POST",
                    latency_ms=latency_ms,
                    status_code=status_code,
                    request_body=payload,
                    response_body=response_content.decode() if response_content else None
                )

    @staticmethod
    async def send_get_request(url, headers, params=None, verify=True, timeout=None):
        await AsyncHttpClient.initialize_session()
        request_timeout = aiohttp.ClientTimeout(*timeout) if isinstance(timeout, tuple) else AsyncHttpClient.timeout

        async with semaphore:  # Limit concurrency
            start_time = asyncio.get_event_loop().time()  # Capture start time
            status_code = None
            response_content = None
            try:
                async with AsyncHttpClient.session.get(url, headers=headers, params=params, timeout=request_timeout) as response:
                    status_code = response.status
                    response.raise_for_status()  # Raise exception for HTTP errors
                    content = await response.read()
                    response_content = content

                    duration = asyncio.get_event_loop().time() - start_time  # Calculate request duration
                    logger.info(f"AsyncHttpClient|GET request to {url} took {duration:.3f} seconds")
                    return AsyncHttpResponse(response, content)
            except (ClientConnectorCertificateError, ClientConnectorError, ClientError) as e:
                logger.error(f"AsyncHttpClient|Connection error for {url}: {e}")
                raise  # Re-raise the exception to be caught by the decorator
            finally:
                # Capture HTTP call metrics for audit logging (always executed)
                duration = asyncio.get_event_loop().time() - start_time
                latency_ms = duration * 1000  # Convert to milliseconds
                AuditMetricsCaptureUtils.capture_http_call_metric(
                    url=url,
                    method="GET",
                    latency_ms=latency_ms,
                    status_code=status_code,
                    response_body=response_content.decode() if response_content else None
                )