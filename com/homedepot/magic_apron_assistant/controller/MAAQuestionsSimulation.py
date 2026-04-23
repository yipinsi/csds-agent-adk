import asyncio

import json
import logging
import time
import random

from fastapi import APIRouter, Query, Request, HTTPException
from fastapi.responses import JSONResponse
from langchain_core.tracers.langchain import wait_for_all_tracers
from pydantic import ValidationError

from com.homedepot.magic_apron_assistant.metrics.MetricsCollector import MetricsCollector
from com.homedepot.magic_apron_assistant.utils.common_utils.RateLimiter import limiter
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantInput import MagicApronAssistantInput

# Define FastAPI Router
simulate_generate_questions_router = APIRouter(prefix="/magic-apron-assistant")
logger = logging.getLogger(__name__)
metrics_collector = MetricsCollector()


@simulate_generate_questions_router.post("/simulate-generate-questions")
@limiter.limit("10/second")  # Overridden rate limit for this route
async def simulate_generate_questions(
        request: Request,
        model_name: str = Query(default="flash25", description="Model Name")
):
    data = {}
    start_time = time.time()
    page_type = "NA"
    device_type = "NA"
    try:
        logger.info(f"Model Name received: {model_name}")

        # Parse and validate input data
        data = await request.json()
        validated_input_data = MagicApronAssistantInput(**data)
        page_type = validated_input_data.pageContext.pageType if validated_input_data.pageContext.pageType.strip() else "NA"
        device_type = validated_input_data.userContext.deviceType if validated_input_data.userContext.deviceType.strip() else "NA"

        session_id = validated_input_data.userContext.sessionId or None
        user_id = validated_input_data.userContext.userIdentities.svocId or validated_input_data.userContext.userIdentities.mcvisId

        simulated_latency_ms = None
        if page_type == "PIP":
            simulated_latency_ms = random.uniform(500, 1500)
        elif page_type == "PLP":
            simulated_latency_ms = random.uniform(500, 1500)
        else:
            simulated_latency_ms = random.uniform(500, 1500)  # fallback/default range
        # Simulate latency sleep (convert ms to seconds)
        await asyncio.sleep(simulated_latency_ms / 1000)

        try:
            mock_sim_response_dict = '{"userContext":{"userIdentities":{"mcvisId":"fallback-userId-simulation","svocId":null},"sessionId":"c0d48f73-a2f1-4d4e-3821-11e9dbb4b17a","storeId":"121","zipCode":"30339","deviceType":"desktop","language":"en-US"},"pageContext":{"pageType":"PIP","referrerPage":"https://www.homedepot.com/p/BLACK-DECKER-15-in-10-AMP-Corded-Electric-Walk-Behind-Push-Lawn-Mower-BEMW472BH/305981750","timestamp":"2025-02-18T21:35:49+00:00"},"responseSummary":{"userQuestion":"how me bathtubs that complement this","summaryAnswer":"Many bathtubs can complement the  48 in. W x 22 in. D x 34 in. H vanity cabinet.  Consider factors like size, style, and color when choosing a complementary bathtub. Explore the recommended products below for inspiration."},"relatedContent":{"relatedSearchResults":[{"itemId":"321712512","description":"Ridge 48 in. W x 22 in. D x 34 in. H Bath Vanity Cabinet without Top in White","category":["Bath","Bathroom Vanities","Bathroom Vanities without Tops"],"brandName":"Home Decorators Collection","href":"https://www.homedepot.com/s/bathtubs%20that%20complement%20the%20Ridge%2048%20in.%20W%20x%2022%20in.%20D%20x%2034%20in.%20H%20Bath%20Vanity%20Cabinet%20in%20White","imageUrl":"https://images.thdstatic.com/productImages/bb544b0f-29ba-40bd-9169-ace89a5a5d9b/svn/home-decorators-collection-bathroom-vanities-without-tops-rg48-wh-64_300.jpg","price":599.0,"averageRating":3.7965,"totalReviews":113.0,"searchTerm":"bathtubs that complement the Ridge 48 in. W x 22 in. D x 34 in. H Bath Vanity Cabinet in White"},{"itemId":"308007593","description":"Winslow 48 in. W x 22 in. D x 35 in. H Single Sink Freestanding Bath Vanity in Antique White with White Marble Top","category":["Bath","Bathroom Vanities","Bathroom Vanities with Tops"],"brandName":"Home Decorators Collection","href":"https://www.homedepot.com/s/bathtubs%20that%20complement%20the%20Ridge%2048%20in.%20W%20x%2022%20in.%20D%20x%2034%20in.%20H%20Bath%20Vanity%20Cabinet%20in%20White","imageUrl":"https://images.thdstatic.com/productImages/032e2c7c-3f7d-4c5f-8cec-c177d7c059b8/svn/home-decorators-collection-bathroom-vanities-with-tops-bf-27003-aw-64_300.jpg","price":1159.0,"averageRating":4.0296,"totalReviews":709.0,"searchTerm":"bathtubs that complement the Ridge 48 in. W x 22 in. D x 34 in. H Bath Vanity Cabinet in White"},{"itemId":"303826389","description":"Sonoma 48 in. Single Sink White Bath Vanity with Carrara Marble Top (Assembled)","category":["Bath","Bathroom Vanities","Bathroom Vanities with Tops"],"brandName":"Home Decorators Collection","href":"https://www.homedepot.com/s/bathtubs%20that%20complement%20the%20Ridge%2048%20in.%20W%20x%2022%20in.%20D%20x%2034%20in.%20H%20Bath%20Vanity%20Cabinet%20in%20White","imageUrl":"https://images.thdstatic.com/productImages/f509f228-d6ef-423a-9cc0-95e0f9140ee1/svn/home-decorators-collection-bathroom-vanities-with-tops-sonoma-48w-64_300.jpg","price":1599.0,"averageRating":3.9714,"totalReviews":2169.0,"searchTerm":"bathtubs that complement the Ridge 48 in. W x 22 in. D x 34 in. H Bath Vanity Cabinet in White"},{"itemId":"321711932","description":"Ridge 36 in. W x 22 in. D x 34 in. H Bath Vanity Cabinet without Top in White","category":["Bath","Bathroom Vanities","Bathroom Vanities without Tops"],"brandName":"Home Decorators Collection","href":"https://www.homedepot.com/s/bathtubs%20that%20complement%20the%20Ridge%2048%20in.%20W%20x%2022%20in.%20D%20x%2034%20in.%20H%20Bath%20Vanity%20Cabinet%20in%20White","imageUrl":"https://images.thdstatic.com/productImages/50c4b917-1972-4a1a-b3f5-679014c3afff/svn/home-decorators-collection-bathroom-vanities-without-tops-rg36-wh-64_300.jpg","price":419.0,"averageRating":3.7965,"totalReviews":113.0,"searchTerm":"bathtubs that complement the Ridge 48 in. W x 22 in. D x 34 in. H Bath Vanity Cabinet in White"}],"recommendations":{}},"suggestedQuestions":["What are the vanity cabinet dimensions?","Does this vanity come with a top?","What material is the cabinet made of?"],"followUpQuestions":[]}'
            final_output = json.loads(mock_sim_response_dict)
        except Exception as e:
            logger.error(f"Error reading mock responses: {e}")
            raise Exception("Error simulating response for retrieval details")

        return JSONResponse(content={"response_time": simulated_latency_ms, "message": final_output},
                            media_type="application/json")

    except ValidationError as e:
        logger.error("Validation Error in generate-questions simulation ", exc_info=True)
        exception_message = ExceptionHandlingUtils.generate_error_response(data, e)
        raise HTTPException(status_code=400, detail=exception_message)

    except Exception as e:
        logger.exception(
            f"Exception in generate-questions simulation | PageType:{page_type} | DeviceType:{device_type}",
            exc_info=True)
        exception_message = ExceptionHandlingUtils.generate_error_response(data, e)
        raise HTTPException(status_code=500, detail=exception_message)

    finally:
        wait_for_all_tracers()
