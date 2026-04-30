"""
Arch 1 — Planner + Remote Tools (single agent, no sub-agents)
==============================================================
A single LlmAgent that delegates BOTH postsale and presale capabilities
to remote APIs as plain tool calls.

  post_sales_retrieval  →  CES deployed NGA agent  (ces.googleapis.com)
  magic_apron_retrieval →  MAA stage API            (api.edge-stage.homedepot.com)

Flow:  user → PlannerToolAgent LLM → [post_sales_retrieval | magic_apron_retrieval] → user

Topology:  single agent, zero hand-offs, zero local tool imports
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from google.adk.agents import LlmAgent
from google.adk.planners import BuiltInPlanner
from google.genai.types import GenerateContentConfig, ThinkingConfig

from arch1_planner_entry_tool.tools.remote_tools import (
    post_sales_retrieval,
    magic_apron_retrieval,
)
from planner_assistant_prompt import PLANNER_ASSISTANT_INSTRUCTION

# ── Planner ────────────────────────────────────────────────────────────────
_planner = BuiltInPlanner(
    thinking_config=ThinkingConfig(include_thoughts=False, thinking_budget=0)
)

root_agent = LlmAgent(
    name="PlannerToolAgent",
    model=os.getenv("GOOGLE_CLOUD_LLM_NAME", "gemini-2.5-flash"),
    description=(
        "Single planner agent that routes all postsale requests to the CES NGA agent "
        "and all presale requests to the Magic Apron Assistant, via remote API calls."
    ),
    instruction=PLANNER_ASSISTANT_INSTRUCTION,
    tools=[post_sales_retrieval, magic_apron_retrieval],
    planner=_planner,
    generate_content_config=GenerateContentConfig(
        max_output_tokens=2000,
        temperature=0,
    ),
)
