from fastapi import APIRouter, Request
from com.homedepot.magic_apron_assistant.utils.common_utils.RateLimiter import limiter

# Define Router
health_check_resource_router = APIRouter(prefix='/magic-apron-assistant/admin')

@health_check_resource_router.get("/health")
async def magic_apron_assistant_health_check(request: Request):
    return "True", 200

# Properly exempt the endpoint from the global rate limiter
limiter.exempt(magic_apron_assistant_health_check)
