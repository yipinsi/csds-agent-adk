"""
Arch 4 — Presale sub-agent (A2A child of postsale entry)
Wraps the Magic Apron Assistant RouterAgent.
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

# SSL bypass for local dev (remove in production)
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import (
    AsyncHttpClient,
)

AsyncHttpClient.ssl_context = False

from a2a.types import AgentCapabilities, AgentCard
from google.adk.a2a.utils.agent_to_a2a import to_a2a
from presale_agent.agent import create_router_agent  # MAA factory

root_agent = create_router_agent(
    model_name=os.environ.get("PRESALE_MODEL_NAME", "flash25"),
)
root_agent.name = "PresaleSubAgent"

_port = int(os.environ.get("PRESALE_A2A_PORT_ARCH4", 8083))
_card = AgentCard(
    name=root_agent.name,
    description=root_agent.description or "Presale sub-agent",
    url=f"http://localhost:{_port}/",
    version="0.0.1",
    capabilities=AgentCapabilities(streaming=True),
    skills=[],
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain"],
)

a2a_app = to_a2a(root_agent, port=_port, agent_card=_card)
