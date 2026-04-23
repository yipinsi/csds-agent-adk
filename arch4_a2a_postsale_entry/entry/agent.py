"""
Arch 4 — Postsale Entry agent (root)
=====================================
The postsale agent is the root.  It handles all order/return/store work
directly and transfers to the presale sub-agent only for product-discovery
questions.

The instruction is the full postsale instruction set with a small addendum
that teaches it when to hand off to PresaleSubAgent.
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from google.adk.agents import LlmAgent
from google.adk.planners import BuiltInPlanner
from google.genai.types import (
    GenerateContentConfig,
    HttpOptions,
    HttpRetryOptions,
    ThinkingConfig,
)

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

from postsale_agent.callbacks.callbacks import (
    check_if_agent_should_run,
    before_agent_guardrails,
    after_agent_guardrails,
    after_model_usage_logger,
)

from arch4_a2a_postsale_entry.presale_a2a.agent import root_agent as presale_sub

from postsale_agent.agent import instructions as _postsale_instructions
from postsale_agent.agent import description as _postsale_description

_PRESALE_ADDENDUM = """

---

## Product Discovery (presale hand-off)

When the customer asks about **product recommendations, specs, buying guides,
project inspiration, or "what should I buy"** questions that are NOT about an
order they already placed, use transfer_to_agent("PresaleSubAgent").
The presale agent will answer and control returns to you afterward.
Do NOT attempt to answer those questions yourself.
"""

_instructions = _postsale_instructions + _PRESALE_ADDENDUM


def _before_agent_callback(callback_context):
    guardrails_result = before_agent_guardrails(callback_context)
    if guardrails_result is not None:
        return guardrails_result
    return check_if_agent_should_run(callback_context)


_disabled_thinking_planner = BuiltInPlanner(
    thinking_config=ThinkingConfig(include_thoughts=False, thinking_budget=0)
)

root_agent = LlmAgent(
    name="PostsaleEntryAgent",
    model=os.environ.get("GOOGLE_CLOUD_LLM_NAME", "gemini-2.5-flash"),
    description=_postsale_description,
    instruction=_instructions,
    tools=[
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
    ],
    sub_agents=[presale_sub],
    before_agent_callback=_before_agent_callback,
    after_model_callback=after_model_usage_logger,
    after_agent_callback=[after_agent_guardrails],
    generate_content_config=GenerateContentConfig(
        max_output_tokens=1000,
        candidate_count=1,
        temperature=0.2,
        response_modalities=["text"],
        http_options=HttpOptions(
            retry_options=HttpRetryOptions(
                attempts=5,
                initial_delay=3,
                max_delay=60,
            )
        ),
    ),
    planner=_disabled_thinking_planner,
)
