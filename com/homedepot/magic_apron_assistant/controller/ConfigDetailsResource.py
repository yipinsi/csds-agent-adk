import logging
import os
import re
from fastapi import APIRouter, Request, HTTPException, Query
from fastapi.responses import JSONResponse

from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator

config_details_resource_router = APIRouter(prefix="/magic-apron-assistant")

logger = logging.getLogger(__name__)


@config_details_resource_router.get("/admin/config/view")
async def view_config():
    try:
        data = await RehubConfigOrchestrator.get_config_service_metadata()
        return JSONResponse(content=data, media_type="application/json")
    except Exception as e:
        logger.exception("Exception in user detail retrieval")
        raise HTTPException(status_code=500, detail={"error": str(e)})


@config_details_resource_router.get("/admin/config/refresh")
async def refresh_config(key: str = Query(..., description="key to authenticate user")):
    try:


        if not is_trusted_user(key):
            raise HTTPException(status_code=401, detail={"error": "Unauthorized"})

        await RehubConfigOrchestrator.refresh_and_sync_configs()
        config_data = await RehubConfigOrchestrator.get_config_service_metadata()
        return JSONResponse(content=config_data)
    except Exception as e:
        raise HTTPException(status_code=500, detail={"error": str(e)})


def is_trusted_user(key):
    if os.getenv("ENV") == "LOCAL":
        return True
    else:
        instance_version = get_instance_version()
        processed_instance_version = re.sub(r'[a-zA-Z+-]', '', instance_version)
        encoded_version = encode_base36_string(processed_instance_version)
        return key == encoded_version

def get_instance_version():
    version = os.environ.get("VERSION")
    logger.info(f"Version: {version}")
    return version


def encode_base36_string(value):
    logger.info(f"Encoding base 36 for: {value}")
    encoded_value = []
    try:
        if not value.strip():
            return ""
        string_array = re.split(r'[.\-]', value.strip())
        for string in string_array:
            if encoded_value:
                encoded_value.append('K')
            encoded_value.append(format(int(string) * 97, 'x'))
    except Exception as e:
        logger.error(f"Exception while base 36 encoding for: {value}...{e}")
    return ''.join(encoded_value)