import asyncio
import base64
import json
import logging
import os
import uuid
from io import BytesIO
from typing import Optional

import requests
from google.cloud import storage
from PIL import Image

from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)


class CloudStorageUtils:
    _instance = None
    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls, *args, **kwargs)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "_initialized"):

            self.client = storage.Client(project=ConfigurationManagerUtils.project_name)

            self._initialized = True
     
    @staticmethod
    def upload_blob(bucket_name, source_file_name, destination_blob_name):
        """Uploads a file to the bucket."""
        bucket = CloudStorageUtils._instance.client.bucket(bucket_name)
        blob = bucket.blob(destination_blob_name)

        blob.upload_from_filename(source_file_name)

        print(
            "File {} uploaded to {}.".format(
                source_file_name, destination_blob_name
            )
        )

    @staticmethod
    def upload_bytes(bucket_name, data: bytes, destination_blob_name: str, content_type: Optional[str] = None):
        """
        Upload raw bytes to the bucket (used for in-memory assets like base64 images).
        """
        bucket = CloudStorageUtils._instance.client.bucket(bucket_name)
        blob = bucket.blob(destination_blob_name)
        blob.upload_from_string(data, content_type=content_type)
        logger.info("Uploaded %s bytes to gs://%s/%s", len(data), bucket_name, destination_blob_name)

    @staticmethod
    def download_blob(bucket_name, source_blob_name, destination_file_name):
        """Downloads a blob from the bucket."""
        bucket = CloudStorageUtils._instance.client.bucket(bucket_name)
        blob = bucket.blob(source_blob_name)

        blob.download_to_filename(destination_file_name)

        print(
            "Blob {} downloaded to {}.".format(
                source_blob_name, destination_file_name
            )
        )

    @staticmethod
    def download_bytes(bucket_name: str, source_blob_name: str) -> bytes:
        """Downloads a blob from the bucket as bytes."""
        bucket = CloudStorageUtils._instance.client.bucket(bucket_name)
        blob = bucket.blob(source_blob_name)
        return blob.download_as_bytes()

    @staticmethod
    def read_blob_as_string(bucket_name, source_blob_name):
        """
        Reads a blob from the bucket and returns its content as a string.
        
        Args:
            bucket_name (str): Name of the GCS bucket
            source_blob_name (str): Path to the blob in the bucket
        
        Returns:
            str: Content of the blob as string
        
        Raises:
            Exception: If the blob cannot be read
        """
        try:
            bucket = CloudStorageUtils._instance.client.bucket(bucket_name)
            blob = bucket.blob(source_blob_name)
            content = blob.download_as_string()
            logger.info(f"Successfully read blob from gs://{bucket_name}/{source_blob_name}")
            return content.decode('utf-8')
        except Exception as e:
            logger.error(f"Error reading blob from gs://{bucket_name}/{source_blob_name}: {e}")
            raise

    # ==================== Async Image Methods ====================
    # These methods provide async wrappers for image upload/download operations,
    # useful for paint agent and other async workflows.

    @staticmethod
    async def upload_image_async(
        image: Image.Image,
        bucket_name: str,
        blob_name: str,
        image_format: str = "JPEG",
        content_type: str = "image/jpeg",
    ) -> str:
        """
        Uploads a PIL Image to GCS asynchronously and returns its URI.
        
        Args:
            image: PIL Image object to upload
            bucket_name: GCS bucket name
            blob_name: Full path/name for the blob in GCS
            image_format: Image format for saving (JPEG, PNG, etc.)
            content_type: MIME type for the uploaded file
            
        Returns:
            GCS URI in format 'gs://bucket-name/blob-name'
        """
        CloudStorageUtils()  # Ensure initialized
        
        bucket = CloudStorageUtils._instance.client.bucket(bucket_name)
        blob = bucket.blob(blob_name)

        # Convert PIL Image to bytes
        img_byte_arr = BytesIO()
        image.save(img_byte_arr, format=image_format)
        img_bytes = img_byte_arr.getvalue()

        # Upload using an async thread
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            None,
            lambda: blob.upload_from_string(img_bytes, content_type=content_type)
        )

        gcs_uri = f"gs://{bucket_name}/{blob_name}"
        logger.info(f"Image uploaded to: {gcs_uri}")
        return gcs_uri

    @staticmethod
    async def download_image_async(gcs_uri: str) -> Image.Image:
        """
        Downloads an image from a GCS URI into a PIL Image asynchronously.
        
        Args:
            gcs_uri: GCS URI in format 'gs://bucket-name/path/to/blob'
            
        Returns:
            PIL Image object
        """
        if not gcs_uri.startswith("gs://"):
            raise ValueError(f"Invalid GCS URI: {gcs_uri}")

        # Extract bucket name and blob path from the URI
        uri_parts = gcs_uri[5:]  # Remove 'gs://'
        bucket_name, blob_name = uri_parts.split('/', 1)

        CloudStorageUtils()  # Ensure initialized
        bucket = CloudStorageUtils._instance.client.bucket(bucket_name)
        blob = bucket.blob(blob_name)

        loop = asyncio.get_running_loop()
        image_bytes = await loop.run_in_executor(None, blob.download_as_bytes)

        return Image.open(BytesIO(image_bytes))

    @staticmethod
    async def convert_gcs_uri_to_base64(gcs_uri: str) -> str:
        """
        Convert a GCS URI to a base64-encoded data URI string.
        
        Args:
            gcs_uri: GCS URI in format 'gs://bucket-name/path/to/image.jpg'
        
        Returns:
            Base64-encoded data URI string in format 'data:image/jpeg;base64,...'
            Returns the original URI if conversion fails.
        """
        if not gcs_uri or not isinstance(gcs_uri, str) or not gcs_uri.startswith("gs://"):
            return gcs_uri

        try:
            # Download the image from GCS
            pil_image = await CloudStorageUtils.download_image_async(gcs_uri)

            # Convert PIL Image to base64
            img_byte_arr = BytesIO()
            pil_image.save(img_byte_arr, format='JPEG')
            img_bytes = img_byte_arr.getvalue()

            # Encode to base64 and create data URI
            base64_encoded = base64.b64encode(img_bytes).decode('utf-8')
            data_uri = f"data:image/jpeg;base64,{base64_encoded}"

            logger.info(f"Converted GCS URI to base64 data URI (length: {len(data_uri)} chars)")
            return data_uri

        except Exception as exc:
            logger.error(f"Failed to convert GCS URI to base64: {exc}", exc_info=True)
            return gcs_uri  # Return original URI on failure

    @staticmethod
    def build_paint_image_path(
        user_id: str,
        session_id: str,
        is_inpainted: bool = False,
        color_name: Optional[str] = None,
        extension: str = ".jpg"
    ) -> str:
        """
        Build a standardized GCS path for paint agent images.
        
        Path structure:
        - User uploads: user-uploads/paint/{mcvsid}/{sessionid}/{image_uuid}.jpg
        - Inpainted images: user-uploads/paint/inpainted-images/{mcvsid}/{sessionid}/{color}_{image_uuid}.jpg
        
        Args:
            user_id: User identifier (mcvsid)
            session_id: Session identifier
            is_inpainted: Whether this is a visualized/inpainted image
            color_name: Color name for inpainted images (will be slugified)
            extension: File extension including dot (e.g., '.jpg')
            
        Returns:
            Blob path string for GCS
        """
        image_id = uuid.uuid4()
        
        if is_inpainted:
            color_prefix = f"{color_name}_" if color_name else ""
            return f"user-uploads/paint/inpainted-images/{user_id or 'unknown'}/{session_id or 'session'}/{color_prefix}{image_id}{extension}"
        else:
            return f"user-uploads/paint/{user_id or 'unknown'}/{session_id or 'session'}/{image_id}{extension}"

    @staticmethod
    def normalize_and_upload_paint_image(
        image_value: str, 
        user_id: str, 
        session_id: str, 
        is_inpainted: bool = False, 
        color_name: str = None
    ) -> str:
        """
        Persist incoming paint images to GCS and return a gs:// URI.
        Supports http/https URLs, data URIs, and raw base64 strings.
        Returns the original value on most failures (logs the reason) but raises if no bucket is configured.
        
        Path structure:
        - User uploads: user-uploads/paint/{mcvsid}/{sessionid}/{image_uuid}.jpg
        - Inpainted images: user-uploads/paint/inpainted-images/{mcvsid}/{sessionid}/{color}_{image_uuid}.jpg
        
        Args:
            image_value: Image data as URL, data URI, base64 string, or GCS URI
            user_id: User identifier (mcvsid)
            session_id: Session identifier
            is_inpainted: Whether this is a visualized/inpainted image
            color_name: Color name for inpainted images
            
        Returns:
            GCS URI in format 'gs://bucket-name/blob-name' or original value on failure
        """
        from com.homedepot.magic_apron_assistant.exceptions.base import InternalServerError
        
        if not isinstance(image_value, str):
            return image_value
        if image_value.startswith("gs://"):
            return image_value

        content_type = "application/octet-stream"
        image_bytes = None

        if image_value.startswith("http://") or image_value.startswith("https://"):
            try:
                resp = requests.get(image_value, timeout=10)
                resp.raise_for_status()
                image_bytes = resp.content
                content_type = resp.headers.get("content-type") or content_type
            except Exception as exc:
                logger.warning("Failed to fetch paint image from URL; leaving value unchanged: %s", exc)
                return image_value
        else:
            raw = image_value
            if image_value.startswith("data:"):
                try:
                    header, raw = image_value.split(",", 1)
                    if ";base64" not in header:
                        return image_value
                    ct = header.split(";")[0].replace("data:", "")
                    content_type = ct or content_type
                except Exception:
                    return image_value
            try:
                image_bytes = base64.b64decode(raw, validate=True)
            except Exception as exc:
                logger.warning("Failed to decode base64 paint image; leaving value unchanged: %s", exc)
                return image_value

        if not ConfigurationManagerUtils.config_data:
            ConfigurationManagerUtils.initialize()
        cfg = ConfigurationManagerUtils.config_data or {}
        bucket = (
            cfg.get("gcp", {}).get("gcs_bucket")
            or cfg.get("config_service", {}).get("gcs_bucket")
            or os.getenv("GCS_BUCKET")
        )
        if not bucket:
            logger.error("GCS bucket is not configured; stopping request processing.")
            raise InternalServerError("GCS bucket is not configured; cannot store paint image.")

        try:
            CloudStorageUtils()  # ensure client initialization
            ext = ""
            if isinstance(content_type, str) and content_type.startswith("image/"):
                ext = content_type.split("/", 1)[1].split(";")[0]
                ext = f".{ext}" if ext else ""
            
            # Build path based on image type
            image_uuid = uuid.uuid4().hex
            if is_inpainted:
                # Inpainted image path: user-uploads/paint/inpainted-images/{mcvsid}/{sessionid}/{color}_{image_uuid}.jpg
                color_prefix = f"{color_name}_" if color_name else ""
                blob_name = f"user-uploads/paint/inpainted-images/{user_id or 'unknown'}/{session_id or 'session'}/{color_prefix}{image_uuid}{ext}"
            else:
                # User upload path: user-uploads/paint/{mcvsid}/{sessionid}/{image_uuid}.jpg
                blob_name = f"user-uploads/paint/{user_id or 'unknown'}/{session_id or 'session'}/{image_uuid}{ext}"
            
            CloudStorageUtils.upload_bytes(bucket, image_bytes, blob_name, content_type=content_type)
            gs_uri = f"gs://{bucket}/{blob_name}"
            logger.info("Normalized paint image to %s", gs_uri)
            return gs_uri
        except Exception as exc:
            logger.warning("Failed to upload paint image to GCS; leaving value unchanged: %s", exc)
            return image_value
