"""
Arch 3 — Silent Planner Router (root agent)
============================================
Classifies the user's request and immediately transfers to the correct
sub-agent.  This agent NEVER answers questions itself — it only routes.

temperature=0, tiny output budget → deterministic, cheap routing.
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from google.adk.agents import LlmAgent
from google.genai.types import GenerateContentConfig

from arch3_a2a_planner_entry.presale_a2a.agent import root_agent as presale_sub
from arch3_a2a_planner_entry.postsale_a2a.agent import root_agent as postsale_sub

_ROUTER_INSTRUCTION = """You are a silent router. Your ONLY job is to decide which sub-agent
should handle the user's message and call transfer_to_agent immediately.

Routing rules:
- Product discovery, "what should I buy", specs, project guides,
  DIY advice, material recommendations → transfer_to_agent("PresaleSubAgent")
- Everything else: order status, cancellations, returns, store info,
  tracking, smalltalk, greetings, complaints → transfer_to_agent("PostsaleSubAgent")

NEVER answer the user yourself.
NEVER explain your routing decision.
Output ONLY the transfer_to_agent call — nothing else.
"""

root_agent = LlmAgent(
    name="PlannerRouter",
    model=os.environ.get("GOOGLE_CLOUD_LLM_NAME", "gemini-2.5-flash"),
    description="Silent router that classifies queries and delegates to presale or postsale sub-agents.",
    instruction=_ROUTER_INSTRUCTION,
    sub_agents=[presale_sub, postsale_sub],
    generate_content_config=GenerateContentConfig(
        max_output_tokens=50,
        temperature=0,
    ),
)
