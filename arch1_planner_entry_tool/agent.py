"""
Arch 1 — Planner + Tool (single agent, no sub-agents)
=======================================================
A new planner LlmAgent with BuiltInPlanner that has ALL capabilities
merged into one tool list: postsale tools (imported directly) +
presale tools (stubs backed by the deployed MAA API).

Flow:  user → planner LLM → [any tool] → user

Topology:  single agent, zero hand-offs
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from google.adk.agents import LlmAgent
from google.adk.planners import BuiltInPlanner
from google.genai.types import GenerateContentConfig, ThinkingConfig

# ── Postsale tools (imported directly from the standalone agent) ───────────
from postsale_agent.tools.tools import (
    get_current_datetime,
    get_instructions_for_user_motivation,
    check_order_status,
    verify_zip_code,
    cancel_order,
)
from postsale_agent.tools.product import get_product_by_id, search_products_by_name
from postsale_agent.tools.home import get_return_eligibility
from postsale_agent.tools.store import get_store_by_id, search_stores_by_zipcode

# ── Presale tools (stubs — wire to deployed MAA API when available) ────────
from arch1_planner_entry_tool.tools.remote_tools import (
    ask_presale_agent,
)

# ── Planner ────────────────────────────────────────────────────────────────
_planner = BuiltInPlanner(
    thinking_config=ThinkingConfig(include_thoughts=False, thinking_budget=0)
)

root_agent = LlmAgent(
    name="PlannerToolAgent",
    model=os.getenv("GOOGLE_CLOUD_LLM_NAME", "gemini-2.5-flash"),
    description=(
        "Single planner agent with the full Home Depot tool set: "
        "order management, returns, product search, and presale assistance."
    ),
    instruction="""You are a Home Depot customer service planner agent.

You have access to two categories of tools:

**Order & Service tools** (postsale):
- check_order_status, verify_zip_code, cancel_order
- get_return_eligibility
- get_product_by_id, search_products_by_name
- get_store_by_id, search_stores_by_zipcode
- get_current_datetime, get_instructions_for_user_motivation

**Product discovery tool** (presale — calls deployed MAA):
- ask_presale_agent: use for product search, specs, project guides, recommendations

Use the postsale tools directly for order/return/store questions.
Use ask_presale_agent only when the customer asks a product question.
Respond in a friendly, concise, conversational tone.
""",
    tools=[
        # postsale
        get_current_datetime,
        get_instructions_for_user_motivation,
        check_order_status,
        verify_zip_code,
        cancel_order,
        get_product_by_id,
        search_products_by_name,
        get_return_eligibility,
        get_store_by_id,
        search_stores_by_zipcode,
        # presale (deployed API stub)
        ask_presale_agent,
    ],
    planner=_planner,
    generate_content_config=GenerateContentConfig(
        max_output_tokens=1000,
        temperature=0.2,
    ),
)
