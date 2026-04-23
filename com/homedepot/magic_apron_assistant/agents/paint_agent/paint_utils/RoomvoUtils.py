# paint_agent/paint_utils/RoomvoUtils.py
"""
Roomvo integration utilities for paint visualization.

This module handles all Roomvo API interactions including:
- Room creation and building
- Visitor management
- Paint visualization API calls
- Access token management
"""

import asyncio
import logging
import os
import time
from io import BytesIO
from typing import Any, Dict, List, Optional

import aiohttp
from PIL import Image

from com.homedepot.magic_apron_assistant.agents.paint_agent import config
from com.homedepot.magic_apron_assistant.agents.paint_agent.config import get_magic_paint_env_value
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.database_utils.CloudStorageUtils import CloudStorageUtils


logger = logging.getLogger(__name__)


async def _get_roomvo_session():
    """Get or create the shared aiohttp session for Roomvo API calls."""
    await AsyncHttpClient.initialize_session()
    return AsyncHttpClient.session


def _truncate_base64_for_logging(value: str, max_length: int = 50) -> str:
    """Truncate base64 or data URI strings for logging, keeping first N characters."""
    if not value or not isinstance(value, str):
        return str(value)
    if value.startswith("data:") or ";base64" in value or len(value) > 200:
        return value[:max_length] + f"... [truncated, len={len(value)}]"
    return value


# Roomvo error types for user-friendly messaging
class RoomvoErrorType:
    """Error types returned by Roomvo API operations."""
    NONE = None
    AUTH_FAILED = "auth_failed"
    ROOM_NOT_FOUND = "room_not_found"
    BAD_REQUEST = "bad_request"
    PERMISSION_DENIED = "permission_denied"
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    IMAGE_DECODE_ERROR = "image_decode_error"
    IMAGE_RESOLUTION_TOO_SMALL = "image_resolution_too_small"
    IMAGE_RESOLUTION_TOO_LARGE = "image_resolution_too_large"
    IMAGE_INVALID_FORMAT = "image_invalid_format"
    NO_WALLS_DETECTED = "no_walls_detected"
    NO_WALLS_IN_IMAGE = "no_walls_in_image"
    NO_PRODUCT_INSTANCES = "no_product_instances"
    NO_VISITOR_ID = "no_visitor_id"
    ROOM_CREATION_FAILED = "room_creation_failed"
    ROOM_BUILD_FAILED = "room_build_failed"
    NO_PRODUCT_ID = "no_product_id"
    UNKNOWN = "unknown"


# User-friendly error messages for each Roomvo error type
# Each message explains: 1) What went wrong, 2) Why it happened, 3) How to fix it
ROOMVO_ERROR_MESSAGES = {
    RoomvoErrorType.NONE: None,
    
    # Authentication & Connection Errors
    RoomvoErrorType.AUTH_FAILED: (
        "I'm having trouble connecting to the paint visualization service right now. "
        "This is a temporary issue on our end. Please wait a moment and try again, "
        "or refresh the page if the problem persists."
    ),
    RoomvoErrorType.PERMISSION_DENIED: (
        "I'm temporarily unable to access the paint visualization service due to a permissions issue. "
        "This usually resolves itself quickly. Please try again in a few seconds."
    ),
    RoomvoErrorType.TIMEOUT: (
        "The paint visualization is taking longer than expected to process your image. "
        "This can happen with detailed room photos. Please try again - if the issue continues, "
        "try uploading a slightly smaller image."
    ),
    RoomvoErrorType.CONNECTION_ERROR: (
        "I lost connection to the paint visualization service while processing your request. "
        "Please check your internet connection and try again. If you're on a stable connection, "
        "this may be a temporary server issue - please retry in a moment."
    ),
    
    # Image Quality & Format Errors
    RoomvoErrorType.IMAGE_RESOLUTION_TOO_SMALL: (
        "Your image resolution is too low for accurate paint visualization. "
        "The visualization tool needs at least 640x480 pixels to detect walls properly. "
        "Please upload a higher resolution photo of your room - most smartphone cameras "
        "will work great!"
    ),
    RoomvoErrorType.IMAGE_RESOLUTION_TOO_LARGE: (
        "Your image file is too large for the visualization tool to process efficiently. "
        "Please resize your photo to under 4096x4096 pixels, or take a new photo with "
        "standard resolution settings. Most phone photos should work without changes."
    ),
    RoomvoErrorType.IMAGE_INVALID_FORMAT: (
        "I couldn't read your image file. The paint visualization tool works best with "
        "JPEG or PNG images. Please save your photo in one of these formats and upload again. "
        "If you took the photo on your phone, it should already be in a compatible format - "
        "try re-uploading or taking a new photo."
    ),
    RoomvoErrorType.IMAGE_DECODE_ERROR: (
        "I had trouble processing the visualization result. This can happen if the image "
        "was corrupted during transfer. Please try uploading your room photo again."
    ),
    
    # Wall & Surface Detection Errors
    RoomvoErrorType.NO_WALLS_DETECTED: (
        "I couldn't detect any walls in your photo. For best results, please upload a photo that:\n"
        "• Shows at least one full wall clearly\n"
        "• Has good lighting (avoid very dark or overexposed images)\n"
        "• Is taken straight-on rather than at an extreme angle\n"
        "• Doesn't have too many objects blocking the walls"
    ),
    RoomvoErrorType.NO_WALLS_IN_IMAGE: (
        "I couldn't find any paintable wall surfaces in your image. This might happen if:\n"
        "• The photo shows mostly furniture, floors, or ceilings\n"
        "• The walls are mostly covered by windows, doors, or artwork\n"
        "• The image is too dark or blurry to analyze\n\n"
        "Please upload a clearer photo showing the walls you'd like to visualize."
    ),
    RoomvoErrorType.NO_PRODUCT_INSTANCES: (
        "I couldn't identify any surfaces to paint in your image. The visualization works best "
        "with clear photos of interior walls. Please try uploading a different photo that shows "
        "the walls of your room more clearly."
    ),
    
    # Session & Room Setup Errors  
    RoomvoErrorType.NO_VISITOR_ID: (
        "I had trouble setting up your visualization session. This is usually a temporary issue. "
        "Please refresh the page and try uploading your image again. Your color selection has been saved."
    ),
    RoomvoErrorType.ROOM_NOT_FOUND: (
        "I couldn't find your room in our system. This can happen if your session expired. "
        "Please upload your room image again and I'll set up a new visualization for you."
    ),
    RoomvoErrorType.ROOM_CREATION_FAILED: (
        "I wasn't able to set up your room for visualization. This is usually caused by an issue "
        "with the image. Please try uploading a different photo of your room, making sure it's "
        "well-lit and shows the walls clearly."
    ),
    RoomvoErrorType.ROOM_BUILD_FAILED: (
        "I had trouble preparing your room for the paint preview. This can happen with complex "
        "room layouts or unusual angles. Please try uploading a photo taken more straight-on, "
        "or try a different room image."
    ),
    
    # Color & Product Errors
    RoomvoErrorType.NO_PRODUCT_ID: (
        "I couldn't find this specific paint color in the visualization system. This might happen "
        "with very new or discontinued colors. Please try selecting a different color from our "
        "catalog - I can help you find similar shades if you'd like!"
    ),
    RoomvoErrorType.BAD_REQUEST: (
        "There was an issue with the visualization request. This could be due to an unsupported "
        "image format or an invalid color selection. Please try:\n"
        "• Uploading a different room photo (JPEG or PNG format)\n"
        "• Selecting a different paint color from the catalog"
    ),
    
    # Generic Fallback
    RoomvoErrorType.UNKNOWN: (
        "Something unexpected went wrong with the paint visualization. Don't worry - your color "
        "selection has been saved! Please try again, and if the problem continues, try uploading "
        "a different room photo. I'm here to help if you need assistance."
    ),
}


class RoomvoServiceUtils:
    """Manages Roomvo access tokens and auto-refresh with caching for performance."""

    _cached_access_token: Optional[str] = None
    _token_expiration_ts: Optional[float] = None
    _refresh_token: Optional[str] = None

    @classmethod
    def _cache_access_token(cls, token: str, expires_in: Optional[int] = None) -> None:
        """Cache the token in memory and environment for reuse."""
        cls._cached_access_token = token
        if expires_in:
            # Keep token until it expires
            cls._token_expiration_ts = time.time() + expires_in
        else:
            # Default to 1 hour if no expiration provided (typical JWT lifetime)
            cls._token_expiration_ts = time.time() + 3600
        os.environ["ROOMVO_ACCESS_TOKEN"] = token
        logger.debug("Roomvo access token cached, expires in %s seconds", expires_in or 3600)

    @classmethod
    def _get_refresh_token(cls) -> str:
        token = get_magic_paint_env_value("ROOMVO_REFRESH_TOKEN") or get_magic_paint_env_value("REFRESH_TOKEN")
        if not token:
            raise ValueError(
                "Roomvo refresh token is not configured. Set ROOMVO_REFRESH_TOKEN or REFRESH_TOKEN in the environment."
            )
        return token

    @classmethod
    def _get_required_permissions(cls) -> List[Dict[str, str]]:
        vendor = config.ROOMVO_VENDOR_ID
        return [
            {"permission": "aperture_api.add_vendor_room", "obj": vendor},
            {"permission": "aperture_api.add_vendor_visitor", "obj": vendor},
        ]

    @classmethod
    async def refresh_roomvo_access_token(cls) -> str:
        """Refresh the Roomvo access token via the Aperture API."""
        payload = {"refresh": cls._get_refresh_token()}
        permissions = cls._get_required_permissions()
        if permissions:
            payload["permissions"] = permissions
        endpoint = f"{config.ROOMVO_API_BASE_URL}/tokens/refresh/"
        headers = {"Content-Type": "application/json"}

        session = await _get_roomvo_session()
        async with session.post(
            endpoint,
            headers=headers,
            json=payload,
            timeout=aiohttp.ClientTimeout(total=config.ROOMVO_TIMEOUT_SECONDS),
            ssl=False,
        ) as response:
            body_text = await response.text()
            if response.status not in (200, 201):
                logger.error(
                    "Failed to refresh Roomvo access token (%s): %s",
                    response.status,
                    body_text,
                )
                raise RuntimeError("Roomvo token refresh failed")

            try:
                token_payload = await response.json()
            except Exception as exc:
                logger.error("Roomvo token refresh response not JSON: %s", exc)
                raise RuntimeError("Roomvo token refresh payload invalid") from exc

            access_token = (
                token_payload.get("access")
                or token_payload.get("access_token")
                or token_payload.get("token")
            )
            if not access_token:
                logger.error(
                    "Roomvo token refresh payload missing access token: %s",
                    token_payload,
                )
                raise RuntimeError("Roomvo token refresh payload missing access token")

            expires_in = token_payload.get("expires_in")
            cls._cache_access_token(access_token, expires_in)
            logger.info("Roomvo access token successfully refreshed")
            return access_token

    @classmethod
    async def get_roomvo_access_token(cls) -> str:
        """Return a cached access token or refresh if needed. Token is cached in memory for performance."""
        # Fast path: return cached token if still valid
        if cls._cached_access_token and cls._token_expiration_ts and time.time() < cls._token_expiration_ts:
            logger.debug("Using cached Roomvo access token (expires in %d seconds)", 
                        int(cls._token_expiration_ts - time.time()))
            return cls._cached_access_token

        # Check environment for token (useful after process restart)
        env_token = get_magic_paint_env_value("ROOMVO_ACCESS_TOKEN") or get_magic_paint_env_value("ACCESS_TOKEN")
        if env_token and env_token != cls._cached_access_token:
            logger.info("Loading Roomvo access token from environment")
            cls._cache_access_token(env_token)
            return env_token

        # No valid cached token - refresh from API
        logger.info("No valid cached token, refreshing from Roomvo API...")
        return await cls.refresh_roomvo_access_token()

    @classmethod
    async def build_roomvo_headers(
        cls, content_type: Optional[str] = "application/json"
    ) -> Dict[str, str]:
        token = await cls.get_roomvo_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers


class RoomvoUtils:
    """Utility class for Roomvo integration - handles room creation, building, and paint visualization."""
    
    @staticmethod
    def detect_safe_search_uri(uri: str) -> None:
        """Run SafeSearch on the image URI, raising if inappropriate content is detected."""
        try:
            import importlib
            vision = importlib.import_module("google.cloud.vision")
            vision_types = importlib.import_module("google.cloud.vision_v1.types")
            Likelihood = getattr(vision_types, "Likelihood")
        except ModuleNotFoundError as exc:
            logger.error("Google Cloud Vision dependency unavailable: %s", exc)
            raise RuntimeError(
                "Safe Search requires the 'google-cloud-vision' package. Install it and retry."
            ) from exc

        client = vision.ImageAnnotatorClient()
        image = vision.Image()
        image.source.image_uri = uri

        response = client.safe_search_detection(image=image)
        safe = response.safe_search_annotation

        likelihood_name = (
            "UNKNOWN",
            "VERY_UNLIKELY",
            "UNLIKELY",
            "POSSIBLE",
            "LIKELY",
            "VERY_LIKELY",
        )

        if (
            safe.adult >= Likelihood.LIKELY
            or safe.violence >= Likelihood.LIKELY
            or safe.racy >= Likelihood.LIKELY
        ):
            raise ValueError("Image was flagged as inappropriate and cannot be processed.")

        if response.error.message:
            raise Exception(
                "{}\nFor more info on error messages, check: "
                "https://cloud.google.com/apis/design/errors".format(response.error.message)
            )

    @staticmethod
    async def get_content_asset(asset_id: str, format_type: str = "json_camel_case") -> str | None:
        """
        Retrieve a content renderer asset from Roomvo Aperture API by ID.

        Args:
            asset_id: ID of the asset to retrieve.
            format_type: Response format ("json_camel_case" or "json_snake_case").

        Returns:
            URL of the rendered image asset or None if not found.
        """
        try:
            url = f"{config.ROOMVO_CONTENT_RENDERER_ENDPOINT}/{asset_id}/"
            params = {"format": format_type}
            session = await _get_roomvo_session()

            for attempt in range(2):
                headers = await RoomvoServiceUtils.build_roomvo_headers()
                async with session.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=aiohttp.ClientTimeout(total=config.ROOMVO_TIMEOUT_SECONDS),
                    ssl=False,
                ) as response:
                    if response.status == 200:
                        image_data = await response.read()
                        logger.info(
                            "Successfully retrieved Roomvo asset %s (%s bytes)",
                            asset_id,
                            len(image_data),
                        )
                        return f"roomvo://asset/{asset_id}"

                    if response.status in (401, 403) and attempt == 0:
                        logger.warning("Roomvo asset fetch unauthorized, refreshing token")
                        await RoomvoServiceUtils.refresh_roomvo_access_token()
                        continue

                    if response.status == 404:
                        logger.error("Roomvo asset %s not found", asset_id)
                        return None

                    logger.error("Roomvo API error: %s", response.status)
                    return None

        except Exception as exc:
            logger.error("Failed to retrieve Roomvo asset %s: %s", asset_id, exc)

        return None

    @staticmethod
    def _parse_roomvo_error(body_text: str) -> str | None:
        """Parse Roomvo 400 error response to determine specific error type."""
        try:
            import json
            error_data = json.loads(body_text)
            
            # Check picture_file errors
            picture_errors = error_data.get("picture_file", [])
            if isinstance(picture_errors, list):
                for err in picture_errors:
                    err_lower = err.lower() if isinstance(err, str) else ""
                    if "too small" in err_lower or "resolution is too small" in err_lower:
                        return RoomvoErrorType.IMAGE_RESOLUTION_TOO_SMALL
                    if "too large" in err_lower or "resolution is too large" in err_lower:
                        return RoomvoErrorType.IMAGE_RESOLUTION_TOO_LARGE
                    if "format" in err_lower or "invalid" in err_lower or "not a valid image" in err_lower:
                        return RoomvoErrorType.IMAGE_INVALID_FORMAT
            
            # Check room_image_url errors  
            url_errors = error_data.get("room_image_url", [])
            if isinstance(url_errors, list):
                for err in url_errors:
                    err_lower = err.lower() if isinstance(err, str) else ""
                    if "too small" in err_lower:
                        return RoomvoErrorType.IMAGE_RESOLUTION_TOO_SMALL
                    if "too large" in err_lower:
                        return RoomvoErrorType.IMAGE_RESOLUTION_TOO_LARGE
                        
            # Check for wall detection errors
            if "wall" in body_text.lower() and ("detect" in body_text.lower() or "found" in body_text.lower()):
                return RoomvoErrorType.NO_WALLS_DETECTED
                
        except (json.JSONDecodeError, TypeError, AttributeError):
            pass
        
        return None

    @staticmethod
    async def create_room(
        image_url: str,
        visitor_id: str,
        product_types: str = "5",
    ) -> dict[str, any] | None:
        """Create a Roomvo room bound to the visitor and return the response payload.
        
        Returns:
            dict with 'room_id', 'payload', and optionally 'error_type' on failure
            None only on unexpected errors
        """

        image_bytes: bytes | None = None
        image_filename = "room_image.jpg"

        if image_url.startswith("gs://"):
            try:
                pil_image = await CloudStorageUtils.download_image_async(image_url)
                if pil_image.mode != "RGB":
                    pil_image = pil_image.convert("RGB")
                buffer = BytesIO()
                pil_image.save(buffer, format="JPEG")
                image_bytes = buffer.getvalue()
                logger.info(
                    "Downloaded GCS image and prepared JPEG payload (%s bytes)",
                    len(image_bytes),
                )
            except Exception as exc:
                logger.error(
                    "Failed to download image from GCS for Roomvo room creation: %s",
                    exc,
                )

        form = aiohttp.FormData()
        form.add_field("vendor", config.ROOMVO_VENDOR_ID)
        form.add_field("visitor", visitor_id)
        form.add_field("product_types", product_types)

        if image_bytes:
            form.add_field(
                "picture_file",
                image_bytes,
                filename=image_filename,
                content_type="image/jpeg",
            )
        else:
            form.add_field("room_image_url", image_url)

        endpoint = f"{config.ROOMVO_ROOMS_PAINT_ENDPOINT}/"
        logger.info("Creating Roomvo room for visitor %s", visitor_id)

        session = await _get_roomvo_session()
        for attempt in range(2):
            headers = await RoomvoServiceUtils.build_roomvo_headers(content_type=None)
            async with session.post(
                endpoint,
                headers=headers,
                data=form,
                timeout=aiohttp.ClientTimeout(total=config.ROOMVO_TIMEOUT_SECONDS),
                ssl=False,
            ) as response:
                body_text = await response.text()
                logger.info("Roomvo create room status: %s", response.status)
                logger.debug("Roomvo create room body: %s", body_text)

                if response.status in (200, 201):
                    try:
                        payload = await response.json()
                    except Exception:
                        logger.warning("Room create response was not JSON; returning None")
                        return None

                    room_id = (
                        payload.get("id")
                        or payload.get("room_id")
                        or payload.get("room")
                        or payload.get("uuid")
                    )
                    if not room_id:
                        logger.error("Roomvo response missing room identifier: %s", payload)
                        return None

                    logger.info("Roomvo room created: %s", room_id)
                    return {"room_id": str(room_id), "payload": payload}

                if response.status in (401, 403) and attempt == 0:
                    logger.warning("Roomvo create room unauthorized, refreshing token")
                    await RoomvoServiceUtils.refresh_roomvo_access_token()
                    continue

                if response.status == 400:
                    logger.error("Roomvo room creation failed with 400: %s", body_text)
                    # Parse the error to return specific error type
                    specific_error = RoomvoUtils._parse_roomvo_error(body_text)
                    if specific_error:
                        return {"room_id": None, "error_type": specific_error}
                    return {"room_id": None, "error_type": RoomvoErrorType.BAD_REQUEST}
                elif response.status == 403:
                    logger.error(
                        "Roomvo authentication/permission issue creating room: %s",
                        body_text,
                    )
                    return {"room_id": None, "error_type": RoomvoErrorType.PERMISSION_DENIED}
                else:
                    logger.error(
                        "Unexpected Roomvo status %s creating room: %s",
                        response.status,
                        body_text,
                    )
                return None

        return None

    @staticmethod
    async def build_room(
        room_id: str,
        visitor_id: str,
        product_types: str = "5",
    ) -> dict[str, any] | None:
        """Trigger Roomvo room build so product instances are populated."""

        endpoint = f"{config.ROOMVO_ROOMS_PAINT_ENDPOINT}/{room_id}/build/"
        data = {
            "vendor": config.ROOMVO_VENDOR_ID,
            "visitor": visitor_id,
            "product_types": product_types,
        }

        logger.info("Building Roomvo room %s", room_id)

        session = await _get_roomvo_session()
        for attempt in range(2):
            headers = await RoomvoServiceUtils.build_roomvo_headers(
                content_type="application/x-www-form-urlencoded"
            )
            async with session.post(
                endpoint,
                headers=headers,
                data=data,
                timeout=aiohttp.ClientTimeout(total=config.ROOMVO_TIMEOUT_SECONDS),
                ssl=False,
            ) as response:
                body_text = await response.text()
                logger.info("Roomvo build status: %s", response.status)
                logger.debug("Roomvo build body: %s", body_text)

                if response.status in (200, 201):
                    try:
                        payload = await response.json()
                        logger.info("Roomvo room built: %s", room_id)
                        return payload
                    except Exception:
                        logger.error("Room build response not JSON decodable")
                        return None

                if response.status in (401, 403) and attempt == 0:
                    logger.warning("Roomvo build unauthorized, refreshing token")
                    await RoomvoServiceUtils.refresh_roomvo_access_token()
                    continue

                if response.status == 400:
                    logger.error("Roomvo room build failed with 400: %s", body_text)
                elif response.status == 403:
                    logger.error(
                        "Roomvo authentication/permission issue building room: %s",
                        body_text,
                    )
                else:
                    logger.error(
                        "Unexpected Roomvo status %s building room: %s",
                        response.status,
                        body_text,
                    )
                return None

        return None

    @staticmethod
    async def ensure_visitor(
        tool_context,
        locale: str | None = None,
        domain: str | None = None,
    ) -> str | None:
        """Fetch or create a Roomvo visitor and persist it in agent state."""
        static_visitor = getattr(config, "ROOMVO_STATIC_VISITOR_ID", None)
        if static_visitor:
            tool_context.state["roomvo_visitor_id"] = static_visitor
            return static_visitor

        existing = tool_context.state.get("roomvo_visitor_id")
        if existing:
            return existing

        payload = {
            "vendor": config.ROOMVO_VENDOR_ID,
            "locale": locale or tool_context.state.get("locale", "en-us"),
            "domain": domain or tool_context.state.get("roomvo_domain", "homedepot.com"),
        }

        endpoint = f"{config.ROOMVO_VISITORS_ENDPOINT}/"
        session = await _get_roomvo_session()
        for attempt in range(2):
            headers = await RoomvoServiceUtils.build_roomvo_headers()
            async with session.post(
                endpoint,
                headers=headers,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=config.ROOMVO_TIMEOUT_SECONDS),
                ssl=False,
            ) as response:
                body_text = await response.text()
                logger.info("Roomvo visitor status: %s", response.status)
                logger.debug("Roomvo visitor body: %s", body_text)

                if response.status in (200, 201):
                    try:
                        data = await response.json()
                    except Exception:
                        logger.error("Visitor creation response was not JSON")
                        return None

                    visitor_id = (
                        data.get("id") or data.get("visitor") or data.get("visitor_id")
                    )
                    if not visitor_id:
                        logger.error("Roomvo visitor response missing ID: %s", data)
                        return None

                    visitor_id = str(visitor_id)
                    tool_context.state["roomvo_visitor_id"] = visitor_id
                    return visitor_id

                if response.status in (401, 403) and attempt == 0:
                    logger.warning("Roomvo visitor unauthorized, refreshing token")
                    await RoomvoServiceUtils.refresh_roomvo_access_token()
                    continue

                logger.error(
                    "Failed to create Roomvo visitor (%s): %s",
                    response.status,
                    body_text,
                )
                return None

        return None

    @staticmethod
    async def call_paint_api(
        image_gcs_url: str,
        selected_color_hex: str,
        tool_context=None,
    ) -> str:
        """Invoke Roomvo paint endpoint with proper query parameters and upload the result to GCS."""
        logger.info("[RoomvoUtils.call_paint_api] ENTRY - image_gcs_url=%s, selected_color_hex=%s",
                   _truncate_base64_for_logging(image_gcs_url), selected_color_hex)

        try:
            # Read from state but create a local dict for updates
            actual_state = getattr(tool_context, "state", {}) if tool_context else {}
            room_id = actual_state.get("roomvo_room_id")
            visitor_id = actual_state.get("roomvo_visitor_id")
            selected_product_id = actual_state.get("selected_color_product_id")
            
            # Prioritize BEHR paint code (color_number) as the SKU for Roomvo
            selected_product_sku = actual_state.get("selected_color_paint_code") or actual_state.get("selected_color_product_sku")
            selected_color_name = actual_state.get("selected_color_name", "N/A")

            if tool_context:
                visitor_id = visitor_id or await RoomvoUtils.ensure_visitor(tool_context)

            if not room_id and visitor_id:
                logger.info("[RoomvoUtils.call_paint_api] No Roomvo room ID found. Creating room on-demand for visitor=%s", visitor_id)
                room_result = await RoomvoUtils.create_room(image_gcs_url, visitor_id)
                if not room_result:
                    logger.error("[RoomvoUtils.call_paint_api] Failed to create room (unexpected error), falling back to original image")
                    if tool_context:
                        tool_context.state["roomvo_last_error_type"] = RoomvoErrorType.ROOM_CREATION_FAILED
                        logger.info("[RoomvoUtils.call_paint_api] Set error type: ROOM_CREATION_FAILED")
                    return image_gcs_url
                
                # Check if room creation returned a specific error type
                if room_result.get("error_type"):
                    error_type = room_result["error_type"]
                    logger.error("[RoomvoUtils.call_paint_api] Room creation failed with specific error: %s", error_type)
                    if tool_context:
                        tool_context.state["roomvo_last_error_type"] = error_type
                        logger.info("[RoomvoUtils.call_paint_api] Set error type: %s", error_type)
                    return image_gcs_url

                room_id = room_result["room_id"]
                logger.info("[RoomvoUtils.call_paint_api] Room created successfully - room_id=%s", room_id)
                if tool_context:
                    tool_context.state["roomvo_room_id"] = room_id
                    tool_context.state["roomvo_room_payload"] = room_result.get("payload")
            elif not room_id:
                logger.error("Unable to create Roomvo room without a visitor ID")
                if tool_context:
                    tool_context.state["roomvo_last_error_type"] = RoomvoErrorType.NO_VISITOR_ID
                    logger.info("[RoomvoUtils.call_paint_api] Set error type: NO_VISITOR_ID")
                return image_gcs_url

            product_instances = actual_state.get("roomvo_product_instances") or []
            if not product_instances and visitor_id:
                build_payload = await RoomvoUtils.build_room(room_id, visitor_id)
                if build_payload:
                    product_instances = build_payload.get("product_instances", [])
                    if tool_context:
                        tool_context.state["roomvo_room_build_payload"] = build_payload
                        tool_context.state["roomvo_product_instances"] = product_instances
                else:
                    logger.error("Unable to build Roomvo room; falling back to original image")
                    if tool_context:
                        tool_context.state["roomvo_last_error_type"] = RoomvoErrorType.ROOM_BUILD_FAILED
                        logger.info("[RoomvoUtils.call_paint_api] Set error type: ROOM_BUILD_FAILED")
                    return image_gcs_url

            # Collect ALL wall instances (product_type == 5) to paint all walls
            wall_instances = [
                instance for instance in product_instances 
                if instance.get("product_type") == 5
            ]
            
            # If no wall instances found, fall back to the first product instance
            if not wall_instances:
                if product_instances:
                    wall_instances = [product_instances[0]]
                    logger.warning("No wall instances found, falling back to first product instance")
                else:
                    logger.error("No product instances available for Roomvo paint")
                    if tool_context:
                        tool_context.state["roomvo_last_error_type"] = RoomvoErrorType.NO_PRODUCT_INSTANCES
                        logger.info("[RoomvoUtils.call_paint_api] Set error type: NO_PRODUCT_INSTANCES")
                    return image_gcs_url

            logger.info("Found %d wall instance(s) to paint: %s", 
                       len(wall_instances), 
                       [inst.get("instance") for inst in wall_instances])
            
            # Store detected walls info in state for frontend consumption
            if tool_context:
                detected_walls = []
                for inst in wall_instances:
                    detected_walls.append({
                        "instance": inst.get("instance"),
                        "product_type": inst.get("product_type"),
                        "surface_type": inst.get("surface_type"),
                        "marker_group": inst.get("marker_group"),
                        "anchor_normalized_row": inst.get("anchor_normalized_row"),
                        "anchor_normalized_col": inst.get("anchor_normalized_col"),
                    })
                tool_context.state["roomvo_detected_walls"] = detected_walls

            # Get product SKU/ID for the selected color (same for all walls)
            if not selected_product_id and not selected_product_sku:
                default_product = wall_instances[0].get("default_product") or {}
                selected_product_id = default_product.get("id")
                selected_product_sku = default_product.get("sku")

            if not selected_product_id and not selected_product_sku:
                logger.error(
                    "No Roomvo product identifier available for color %s",
                    selected_color_hex,
                )
                if tool_context:
                    tool_context.state["roomvo_last_error_type"] = RoomvoErrorType.NO_PRODUCT_ID
                    logger.info("[RoomvoUtils.call_paint_api] Set error type: NO_PRODUCT_ID")
                return image_gcs_url

            paint_endpoint = f"{config.ROOMVO_ROOMS_PAINT_ENDPOINT}/{room_id}/paint/"
            session = await _get_roomvo_session()
            
            # Build params for ALL wall instances in a SINGLE API call
            painted_image = None
            
            # Filter valid wall instances
            valid_wall_instances = [
                inst for inst in wall_instances 
                if inst.get("instance") is not None and inst.get("product_type") is not None
            ]
            
            if not valid_wall_instances:
                logger.error("No valid wall instances to paint")
                if tool_context:
                    tool_context.state["roomvo_last_error_type"] = RoomvoErrorType.NO_WALLS_IN_IMAGE
                    logger.info("[RoomvoUtils.call_paint_api] Set error type: NO_WALLS_IN_IMAGE")
                return image_gcs_url
            
            # Build params with repeatable parameters for all walls
            params: list[tuple] = [
                ("vendor", config.ROOMVO_VENDOR_ID),
                ("visitor", visitor_id),
            ]
            
            # Add product identifier and wall params for EACH wall instance
            for wall_inst in valid_wall_instances:
                product_orientation = wall_inst.get("product_orientation") or 0
                product_instance_id = wall_inst.get("instance")
                product_type = wall_inst.get("product_type")
                
                # Add product SKU/ID for this wall (same color for all walls)
                if selected_product_sku:
                    params.append(("product_sku", selected_product_sku))
                elif selected_product_id:
                    params.append(("product_id", selected_product_id))
                
                # Add the wall-specific params
                params.append(("product_type", str(product_type)))
                params.append(("product_orientation", str(product_orientation)))
                params.append(("product_instance", str(product_instance_id)))
            
            logger.info("[RoomvoUtils.call_paint_api] Painting %d wall(s) in single API call - endpoint=%s, instances=%s", 
                       len(valid_wall_instances),
                       paint_endpoint,
                       [inst.get("instance") for inst in valid_wall_instances])

            for attempt in range(2):
                headers = await RoomvoServiceUtils.build_roomvo_headers(content_type=None)
                try:
                    async with session.get(
                        paint_endpoint,
                        headers=headers,
                        params=params,
                        timeout=aiohttp.ClientTimeout(total=config.ROOMVO_TIMEOUT_SECONDS),
                        ssl=False,
                    ) as response:
                        # Store status and params as separate state items
                        if tool_context:
                            tool_context.state["roomvo_last_paint_status"] = response.status
                            tool_context.state["roomvo_last_paint_params"] = str(params)

                        if response.status == 200:
                            try:
                                image_bytes = await response.read()
                            except aiohttp.ClientConnectionError as exc:
                                if attempt == 0:
                                    logger.warning("Roomvo paint read failed (%s). Retrying...", exc)
                                    continue
                                logger.error("Roomvo paint read failed: %s", exc)
                                break

                            try:
                                painted_image = Image.open(BytesIO(image_bytes))
                                painted_image.load()
                                logger.info("Successfully painted all %d wall(s) in single call", len(valid_wall_instances))
                                
                                # Store image dimensions in state for frontend
                                if tool_context:
                                    tool_context.state["visualization_image_size"] = {
                                        "width": painted_image.width,
                                        "height": painted_image.height
                                    }
                            except Exception as exc:
                                logger.error("Failed to decode Roomvo image bytes: %s", exc, exc_info=True)
                            break  # Success

                        # Error handling for non-200 responses
                        if response.status in (401, 403) and attempt == 0:
                            logger.warning("Roomvo paint API unauthorized, refreshing token")
                            await RoomvoServiceUtils.refresh_roomvo_access_token()
                            continue

                        error_text = await response.text()
                        logger.error(f"Roomvo paint API returned status {response.status}")
                        logger.error(f"Response body: {error_text[:500]}")
                        
                        if response.status == 404:
                            logger.error("Roomvo room or paint endpoint not found: %s", paint_endpoint)
                        elif response.status == 403:
                            logger.error("Roomvo API permission denied for paint operation")
                        elif response.status == 400:
                            logger.error("Bad request to Roomvo API - check params: %s", params)
                        else:
                            logger.error("Roomvo paint API error %s: %s", response.status, error_text)
                        break
                        
                except aiohttp.ClientError as client_exc:
                    logger.error(f"HTTP client error during Roomvo paint API call: {client_exc}", exc_info=True)
                    break
                except asyncio.TimeoutError as timeout_exc:
                    logger.error(f"Timeout calling Roomvo paint API after {config.ROOMVO_TIMEOUT_SECONDS}s: {timeout_exc}")
                    break
            
            # After painting all walls, upload the final result
            if painted_image is None:
                logger.error("Failed to paint walls, falling back to original image")
                return image_gcs_url
            
            walls_painted = len(valid_wall_instances)
            logger.info("Successfully painted %d wall(s)", walls_painted)

            # Get user and session IDs from tool_context state
            user_id = actual_state.get("user_id")
            session_id = actual_state.get("session_id")
            
            # Get color name for the file path
            color_name_slug = actual_state.get("selected_color_name", "unknown").replace(" ", "_").lower()
            
            # Build path and upload inpainted image
            blob_name = CloudStorageUtils.build_paint_image_path(
                user_id=user_id or "unknown",
                session_id=session_id or "session",
                is_inpainted=True,
                color_name=color_name_slug,
                extension=".jpg"
            )
            
            gcs_uri = await CloudStorageUtils.upload_image_async(
                painted_image,
                bucket_name=config.IMAGE_BUCKET_NAME,
                blob_name=blob_name,
                image_format="JPEG",
                content_type="image/jpeg"
            )
            
            logger.info("[RoomvoUtils.call_paint_api] EXIT - success, visualization uploaded to: %s", 
                       _truncate_base64_for_logging(gcs_uri))
            
            # Update tool_context state
            if tool_context:
                tool_context.state["roomvo_last_visualization_uri"] = gcs_uri
                tool_context.state["roomvo_walls_painted_count"] = walls_painted
            
            return gcs_uri

        except Exception as exc:
            logger.error("[RoomvoUtils.call_paint_api] ERROR - failed to call Roomvo paint API: %s", exc, exc_info=True)
            return image_gcs_url

        return image_gcs_url
