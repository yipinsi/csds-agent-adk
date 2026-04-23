"""
Presale agent entrypoint for Google ADK.

Wraps the Magic Apron Assistant RouterAgent (com.homedepot.magic_apron_assistant)
as an ADK-discoverable root_agent using InMemorySessionService.
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from google.adk.sessions import InMemorySessionService
from com.homedepot.magic_apron_assistant.agents.router_agent.RouterAgent import (
    create_router_agent,
)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import (
    AsyncHttpClient,
)

# Disable SSL verification for local dev — HD internal APIs use a private CA
# not present on developer machines. Replace with initialize_ssl(pem_path) once
# you have the tls-truststore.pem from the Vulcan JKS.
AsyncHttpClient.ssl_context = False

_session_service = InMemorySessionService()

root_agent = create_router_agent(
    model_name=os.getenv("PRESALE_MODEL_NAME", "flash25"),
    session_service=_session_service,
)
