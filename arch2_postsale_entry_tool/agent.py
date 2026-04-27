"""
Arch 2 — Postsale Entry + Tool (single agent, no sub-agents)
=============================================================
The postsale agent (same instructions, same persona) with the presale
stub tool appended to its tool list.  No planner, no sub-agents.

Flow:  user → postsale LLM → [postsale tools OR ask_presale_agent] → user

Topology:  single agent, zero hand-offs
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

# ── Postsale tools (imported directly) ────────────────────────────────────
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

# ── Presale stub (wire to deployed MAA API when available) ─────────────────
from arch2_postsale_entry_tool.tools.remote_tools import ask_presale_agent

# ── Postsale callbacks (same as standalone) ────────────────────────────────
from postsale_agent.callbacks.callbacks import (
    check_if_agent_should_run,
    before_agent_guardrails,
    after_agent_guardrails,
    after_model_usage_logger,
)

# Same instructions as standalone postsale_agent, with one extra paragraph
# that instructs the LLM to delegate product-discovery questions to the stub.
_PRESALE_ADDENDUM = """

---

## Product Discovery — using ask_presale_agent

You have a tool `ask_presale_agent` that connects to a product-discovery specialist.
Use it whenever the customer's question is about finding, comparing, or learning about products.

### Call ask_presale_agent when the customer asks about:
- Product recommendations, comparisons, or "what should I buy"
- Specs, features, buying guides, or project inspiration
- Store availability, pricing, or DIY advice
- Any general Home Depot product question not tied to an existing order

### Arguments to pass:
- `user_question`: the customer's current question. You do NOT need to repeat prior
  MAA conversation context — the Magic Apron Assistant maintains its own conversation
  history across calls within the same session. However, if the question references
  something from a prior order/return turn (product name, brand, model, order details,
  return reason), enrich this field with those facts — MAA has no visibility into the
  postsale conversation. For pure product questions with no postsale context, pass the
  question as stated.
- `zip_code`: use the ZIP code the customer provided earlier in the conversation, or default "30339"
- `store_id`: use the store ID if known, otherwise omit (defaults to "121")
- `item_id`: provide ONLY when the customer is asking about a specific product they are viewing or referencing by item ID

### Do NOT call ask_presale_agent when:
- The customer is asking about an existing order (use your order tools instead)
- The customer is mid-return or mid-cancellation flow (finish that first)

### Tool-scope constraints (hard rules):
- **search_products_by_name** and **get_product_by_id**: use ONLY to look up a product already referenced in an existing order. Never for general product recommendations or browsing.
- **search_stores_by_zipcode** and **get_store_by_id**: use ONLY for return drop-off or order-related store lookups. Never to help a customer find where to buy a product.
- For all product discovery, always call `ask_presale_agent` — never answer from memory.

### Mid-conversation continuity:
- If you called `ask_presale_agent` and it asked a clarifying follow-up (e.g. "what's your zip code?"), pass the customer's reply to `ask_presale_agent` in the next call with the updated parameters.
- Keep calling `ask_presale_agent` for follow-up product questions until the customer switches back to an order/return topic.

## Presenting product results:
- When the tool returns product listings (best matches, related products), you should include the product details in your response: product name, brand, price, rating, and link.
- Present the products in a clean, readable format. You may rephrase the surrounding prose, but the product data itself must be preserved.
"""

# Pull the full instruction block from the standalone agent at import time
# so we don't duplicate thousands of characters here.
from postsale_agent.agent import instructions as _postsale_instructions
from postsale_agent.agent import description as _postsale_description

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
    name="PostsaleEntryToolAgent",
    model=os.environ.get("GOOGLE_CLOUD_LLM_NAME", "gemini-2.5-flash"),
    description=_postsale_description,
    instruction=_instructions,
    tools=[
        # postsale tools (unchanged)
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
        # presale tool (stub → deployed MAA API)
        ask_presale_agent,
    ],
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
