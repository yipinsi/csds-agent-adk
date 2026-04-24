"""
Arch 3 — Presale sub-agent (A2A peer)
Wraps the Magic Apron Assistant RouterAgent for product discovery.

Serve with:
  uvicorn arch3_a2a_planner_entry.presale_a2a.agent:a2a_app --host localhost --port 8001
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import (
    AsyncHttpClient,
)

AsyncHttpClient.ssl_context = False  # SSL bypass for local dev

from a2a.types import AgentCapabilities, AgentCard
from google.adk.a2a.utils.agent_to_a2a import to_a2a
from presale_agent.agent import create_router_agent

root_agent = create_router_agent(
    model_name=os.environ.get("PRESALE_MODEL_NAME", "flash25"),
)
root_agent.name = "PresaleSubAgent"

_port = int(os.environ.get("PRESALE_A2A_PORT", 8082))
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
