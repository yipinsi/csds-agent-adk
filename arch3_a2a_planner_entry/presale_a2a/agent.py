"""
Arch 3 — Presale sub-agent (A2A peer)
Wraps the Magic Apron Assistant RouterAgent for product discovery.
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

# SSL bypass for local dev (remove in production)
from com.homedepot.magic_apron_assistant.clients.async_http_client import (
    AsyncHttpClient,
)

AsyncHttpClient.ssl_context = False

from presale_agent.agent import create_router_agent  # MAA factory

root_agent = create_router_agent(
    name="PresaleSubAgent",
    description=(
        "Product discovery specialist: answers product questions, "
        "buying guides, specs, project advice, and recommendations."
    ),
)
