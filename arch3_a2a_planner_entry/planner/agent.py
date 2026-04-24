"""
Arch 3 — A2A Planner Router
============================
Routes every user turn to the correct remote sub-agent via A2A protocol.
Sub-agents run as independent uvicorn servers (see run_subagents.sh).

Topology:
  PlannerRouter  (this agent, served by adk web)
  ├── PresaleSubAgent   → http://localhost:8001  (to_a2a)
  └── PostsaleSubAgent  → http://localhost:8002  (to_a2a)
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from google.adk.agents import LlmAgent
from google.adk.agents.remote_a2a_agent import (
    AGENT_CARD_WELL_KNOWN_PATH,
    RemoteA2aAgent,
)
from google.genai.types import GenerateContentConfig

from arch3_a2a_planner_entry.planner.prompt import ROUTER_INSTRUCTIONS

_PRESALE_URL = os.environ.get(
    "PRESALE_A2A_URL", f"http://localhost:{os.environ.get('PRESALE_A2A_PORT', 8082)}"
)
_POSTSALE_URL = os.environ.get(
    "POSTSALE_A2A_URL", f"http://localhost:{os.environ.get('POSTSALE_A2A_PORT', 8081)}"
)

presale_sub = RemoteA2aAgent(
    name="PresaleSubAgent",
    description="Product discovery: product questions, buying guides, specs, project advice, store info.",
    agent_card=f"{_PRESALE_URL}{AGENT_CARD_WELL_KNOWN_PATH}",
    use_legacy=True,
)

postsale_sub = RemoteA2aAgent(
    name="PostsaleSubAgent",
    description="Post-sale: orders, returns, tracking, cancellations, refunds.",
    agent_card=f"{_POSTSALE_URL}{AGENT_CARD_WELL_KNOWN_PATH}",
    use_legacy=True,
)

root_agent = LlmAgent(
    name="PlannerRouter",
    model=os.environ.get("GOOGLE_CLOUD_LLM_NAME", "gemini-2.5-flash"),
    description="Router that classifies customer intent and delegates to presale or postsale specialists via A2A.",
    instruction=ROUTER_INSTRUCTIONS,
    sub_agents=[presale_sub, postsale_sub],
    generate_content_config=GenerateContentConfig(
        temperature=0,
    ),
)
