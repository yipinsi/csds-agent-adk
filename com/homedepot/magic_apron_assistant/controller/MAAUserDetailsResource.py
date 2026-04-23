import json
import logging
import time
from fastapi import APIRouter, Query, HTTPException
from fastapi.responses import JSONResponse
from langchain_core.tracers.langchain import wait_for_all_tracers
from com.homedepot.magic_apron_assistant.utils.database_utils.BigTableUtils import BigTableUtils
from com.homedepot.magic_apron_assistant.metrics.MetricsCollector import MetricsCollector

# Initialize FastAPI Router
user_details_resource_router = APIRouter(prefix="/magic-apron-assistant")

logger = logging.getLogger(__name__)
metrics_collector = MetricsCollector()


@user_details_resource_router.get("/retrieve-user-details")
async def retrieve_user_details(
        user_id: str = Query(..., description="User ID to fetch details"),
        num_versions: int = Query(1, description="Number of versions to retrieve")
):
    start_time = time.time()
    try:
        # Retrieve user details
        final_output: dict = BigTableUtils.get_data_by_userid(user_id, num_versions)

        # Log latency
        latency_ms = (time.time() - start_time) * 1000
        logger.info(f"Total response time: {latency_ms:.2f} ms")

        # Return JSON Response
        return JSONResponse(content=json.loads(final_output), media_type="application/json")

    except Exception as e:
        logger.exception("Exception in user detail retrieval")
        raise HTTPException(status_code=500, detail="An internal error occurred")

    finally:
        wait_for_all_tracers()
