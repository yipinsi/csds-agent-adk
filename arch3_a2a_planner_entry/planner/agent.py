"""
Arch 3 — A2A Planner Router
============================
Routes every user turn to the correct remote sub-agent via A2A protocol.
Sub-agents run as independent uvicorn servers (see run_subagents.sh).

Topology:
  PlannerRouter  (this agent, served by adk web)
  ├── PresaleSubAgent   → http://localhost:8082  (to_a2a)
  └── PostsaleSubAgent  → http://localhost:8081  (to_a2a)
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from a2a.client.client import ClientConfig as A2AClientConfig
from a2a.client.client_factory import ClientFactory as A2AClientFactory
from google.adk.agents import LlmAgent
from google.adk.agents.remote_a2a_agent import (
    AGENT_CARD_WELL_KNOWN_PATH,
    RemoteA2aAgent,
)
from google.adk.models.llm_response import LlmResponse
from google.genai.types import GenerateContentConfig

_streaming_factory = A2AClientFactory(config=A2AClientConfig(streaming=True))

from arch3_a2a_planner_entry.planner.prompt import ROUTER_INSTRUCTIONS

# ---------------------------------------------------------------------------
# Callback: suppress the extra LLM turn ADK gives the parent after a
# sub-agent responds.  We look at the events since the last user message;
# if a sub-agent already produced a text response, we return an empty
# LlmResponse so the planner doesn't generate a duplicate.
# ---------------------------------------------------------------------------
_SUB_AGENT_NAMES = {"PresaleSubAgent", "PostsaleSubAgent"}


def _skip_if_sub_agent_answered(callback_context, llm_request):
    """before_model_callback — skip LLM call when a sub-agent already replied.

    With A2A streaming enabled, the sub-agent's text already streamed as
    partial events.  We return content=None to suppress the parent's
    redundant LLM turn without duplicating the response.
    """
    for event in reversed(callback_context.session.events):
        # Stop scanning once we hit the most recent user message
        if event.author == "user":
            break
        # A sub-agent already responded with text → suppress this LLM call
        if (
            event.author in _SUB_AGENT_NAMES
            and event.content
            and event.content.parts
            and any(
                p.text for p in event.content.parts if hasattr(p, "text") and p.text
            )
        ):
            return LlmResponse(content=None)
    return None  # no sub-agent response found → proceed normally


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
    a2a_client_factory=_streaming_factory,
    use_legacy=False,
)

postsale_sub = RemoteA2aAgent(
    name="PostsaleSubAgent",
    description="Post-sale: orders, returns, tracking, cancellations, refunds.",
    agent_card=f"{_POSTSALE_URL}{AGENT_CARD_WELL_KNOWN_PATH}",
    a2a_client_factory=_streaming_factory,
    use_legacy=False,
)

root_agent = LlmAgent(
    name="PlannerRouter",
    model=os.environ.get("GOOGLE_CLOUD_LLM_NAME", "gemini-2.5-flash"),
    description="Router that classifies customer intent and delegates to presale or postsale specialists via A2A.",
    instruction=ROUTER_INSTRUCTIONS,
    sub_agents=[presale_sub, postsale_sub],
    before_model_callback=_skip_if_sub_agent_answered,
    generate_content_config=GenerateContentConfig(
        temperature=0,
    ),
)
