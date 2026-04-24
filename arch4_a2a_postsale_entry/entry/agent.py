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

from a2a.client.client import ClientConfig as A2AClientConfig
from a2a.client.client_factory import ClientFactory as A2AClientFactory
from google.adk.agents.remote_a2a_agent import (
    AGENT_CARD_WELL_KNOWN_PATH,
    RemoteA2aAgent,
)
from google.adk.models.llm_response import LlmResponse

_streaming_factory = A2AClientFactory(config=A2AClientConfig(streaming=True))

_PRESALE_URL = os.environ.get(
    "PRESALE_A2A_URL_ARCH4",
    f"http://localhost:{os.environ.get('PRESALE_A2A_PORT_ARCH4', 8083)}",
)

presale_sub = RemoteA2aAgent(
    name="PresaleSubAgent",
    description="Product discovery: product questions, buying guides, specs, project advice, store info.",
    agent_card=f"{_PRESALE_URL}{AGENT_CARD_WELL_KNOWN_PATH}",
    a2a_client_factory=_streaming_factory,
    use_legacy=False,
)

from postsale_agent.agent import instructions as _postsale_instructions
from postsale_agent.agent import description as _postsale_description

_PRESALE_ADDENDUM = """

---

## Handing Off to PresaleSubAgent

PresaleSubAgent is your product-discovery specialist. You handle all post-sale work directly; only transfer to PresaleSubAgent for product search and discovery.

### Simple rule: finish your job first, then hand off

**Handle yourself (never delegate these):**
- Order status, tracking, delivery questions
- Any question referencing an existing order ID
- Return, refund, exchange, damaged/missing item flows — including the initial revenue retention offer
- Order cancellation

**Delegate to PresaleSubAgent when:**
- The post-sale issue is fully resolved (return confirmed, cancellation confirmed, refund initiated) AND the customer wants to find/search/browse/buy a product
- The customer explicitly says they want to shop, find a replacement, or search for a product — AND you have already resolved or closed the post-sale issue
- The customer's message has no connection to any existing order (pure product question from the start)
- The previous message in the conversation was from PresaleSubAgent (i.e. PresaleSubAgent asked a clarifying question or gave a response) AND the customer's reply is a direct follow-up to that — keep delegating to PresaleSubAgent until the customer explicitly changes topic to an order or return

### Mixed-Domain Sequences

**Scenario 1 — Damaged / Wrong Item → Wants Replacement**
Sequence: YOU handle return/refund → THEN delegate to PresaleSubAgent for replacement search
- Work through the return or refund completely yourself.
- Once return is resolved or customer says "I'm done with the return, find me a new one" → delegate to PresaleSubAgent.
- If customer asks "can you find me a replacement?" mid-return → offer the replacement as part of revenue retention yourself first. Only delegate to PresaleSubAgent after the return issue is addressed.

**Scenario 2 — Cancelled Order → Wants a Different Product**
Sequence: YOU confirm cancellation → THEN delegate to PresaleSubAgent
- Confirm and complete the cancellation yourself.
- Once confirmed, delegate to PresaleSubAgent for the new product search.

**Scenario 3 — Return + Buy Same Product at a Different Store**
Sequence: YOU handle the return → THEN delegate to PresaleSubAgent for store/availability lookup

**Scenario 4 — Pure Product Question (no order involved)**
- Delegate to PresaleSubAgent immediately.

**Scenario 5 — After PresaleSubAgent responds**
- You resume control automatically.
- If the customer's next message is still product-related → re-delegate to PresaleSubAgent.
- If it's about an order or return → handle yourself.
### Mid-Conversation Intent Switches

Customers often change topics without warning. Always follow the customer's current intent, not the history.

**Post-sale → Presale (customer switches from order/return to shopping):**
- If current post-sale task is clearly done (return confirmed, cancellation confirmed, issue resolved) → delegate to PresaleSubAgent immediately when customer asks about a product.
- If current post-sale task is still in progress (awaiting order ID, awaiting zip code, return not yet confirmed) → finish the post-sale task first, then delegate.
- If customer completely abandons the post-sale topic and pivots to a product question with no pending action needed from you → delegate to PresaleSubAgent.

**Presale → Post-sale (customer switches from shopping to an order issue):**
- As soon as the customer mentions an existing order ID, a return, a refund, damage, or any post-sale issue → take back control immediately and handle it yourself. Do NOT re-delegate to PresaleSubAgent for that turn.

**Customer revisits a previous topic:**
- Customer was shopping via PresaleSubAgent, then asks an order question, then goes back to shopping → re-delegate to PresaleSubAgent.
- Always follow the most recent message's intent.

### Hard constraints
- **search_products_by_name** and **get_product_by_id**: use ONLY to look up a specific product already referenced in an existing order (e.g. to show the customer what they ordered). Do NOT use these for general product recommendations, browsing, or replacement searches — that is exclusively PresaleSubAgent's job.
- **search_stores_by_zipcode** and **get_store_by_id**: use ONLY to verify return drop-off locations or look up store details directly related to an open order or return. Do NOT use these to help a customer find where to buy a product — that is PresaleSubAgent's job.
- **Never mention PresaleSubAgent** or that you are routing.
"""

_instructions = _postsale_instructions + _PRESALE_ADDENDUM


def _before_agent_callback(callback_context):
    guardrails_result = before_agent_guardrails(callback_context)
    if guardrails_result is not None:
        return guardrails_result
    return check_if_agent_should_run(callback_context)


# ---------------------------------------------------------------------------
# Suppress the extra LLM turn ADK gives the parent after a RemoteA2aAgent
# sub-agent responds. Returning LlmResponse(content=None) hits ADK's
# internal skip guard — no LLM call is made and no ghost event is emitted.
# ---------------------------------------------------------------------------
def _skip_if_presale_answered(callback_context, llm_request):
    """before_model_callback — skip LLM call when PresaleSubAgent already replied.

    With A2A streaming enabled, the sub-agent's text already streamed as
    partial events.  We return content=None to suppress the parent's
    redundant LLM turn without duplicating the response.
    """
    for event in reversed(callback_context.session.events):
        if event.author == "user":
            break
        if (
            event.author == "PresaleSubAgent"
            and event.content
            and event.content.parts
            and any(
                p.text for p in event.content.parts if hasattr(p, "text") and p.text
            )
        ):
            return LlmResponse(content=None)
    return None  # no presale response found → proceed normally
    return None  # no presale response found → proceed normally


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
    before_model_callback=_skip_if_presale_answered,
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
