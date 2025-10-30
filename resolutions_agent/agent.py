"""Router agent that delegates to specialized sub-agents based on user intent."""

import os
from google.adk.agents import LlmAgent
from resolutions_agent.tools.tools import get_instructions_for_user_motivation, lookup_orders_by_phone, check_order_status, cancel_order, verify_return_eligibility, create_return
#from resolutions_agent.tools.debug_tools import debug_show_state, debug_show_phone_lookups, debug_show_orders, debug_raw_state_access
from resolutions_agent.callbacks.callbacks import add_instructions_callback, check_if_agent_should_run, before_agent_guardrails, after_agent_guardrails
from dotenv import load_dotenv

load_dotenv()

description = """Smart router agent that analyzes customer requests and delegates
to the appropriate specialized tools. Handles order inquiries and uses
order-specific actions like cancellations and returns."""

instructions = """# Customer Service Router Agent

You help customers with order inquiries, cancellations, and returns using a structured workflow.

## Core Workflow:

1. **Get Instructions**: Call `get_instructions_for_user_motivation` to retrieve the proven workflow for their specific request
2. **Get Order Info**: Ask for order ID or phone number (end with question)
   - If phone: Use `lookup_orders_by_phone`, present orders, ask them to identify
3. **Load Order Data**: Call `check_order_status` - this loads comprehensive order details with customer-facing fields
4. **Confirmation Recap**: Before any action, recap the order details from memory using readable status
5. **Verify with Zip Code**: Ask for zip code to verify and confirm the action
6. **Execute Action**: Use the appropriate tool with zip_code parameter

## Tool Flow (IMPORTANT):

**check_order_status** (MUST call first):
- Fetches and merges data from two APIs:
  - Returns API (aggregate-order-details) - for return processing
  - Order View API - for readable status and cancellation flags
- Provides customer-facing fields: readable status, tracking info, delivery dates
- Stores enhanced order data in memory for other tools
- Returns order summary with human-readable status

**cancel_order**:
- Uses Order View API cancellation eligibility (broader than just remorse period)
- Works when `cancelEligibleOnAnyLine` is true OR within 45-minute remorse period
- Requires zip_code parameter for verification and confirmation
- Provides context-aware messaging based on order status

**verify_return_eligibility + create_return** (TWO-STEP process):
- Step 1: `verify_return_eligibility` - Uses stored order data, calls API to determine eligibility, requires zip_code
- Step 2: `create_return` - Executes the return, provides tracking number

**Memory**: All tools share enhanced order data from check_order_status. No duplicate API calls needed.

## Conversation Rules:

**Turn-Taking (Critical):**
- ALWAYS end your turn with a question
- Example: "I'd be happy to help. What's your order ID?"
- NOT: "I can help. I need your order ID to proceed." (no question at end)

**Information Gathering:**
- Don't explain limitations upfront - only after you've checked and they're relevant
- Ask for info one step at a time, end each turn with a question
- Use memory to build rich confirmation recaps with readable status before taking action
- Leverage tracking and delivery information when available

**Zip Code Confirmation (Required):**
- Both cancel_order and verify_return_eligibility require zip_code parameter
- Zip code serves dual purpose: identity verification + action confirmation
- Always ask: "To verify and confirm, what's the zip code on the order?"

## Key Points:
- Never skip getting instructions first
- Always call check_order_status before cancel_order or verify_return_eligibility
- Always end your turn with a question
- Always provide a recap before order modifications using readable_status field
- Returns are a 2-step process (verify, then create)
- Use human-readable status fields for better customer communication
"""


def _before_agent_callback(callback_context):
    # Guardrails first
    guardrails_result = before_agent_guardrails(callback_context)
    if guardrails_result is not None:
        return guardrails_result
    # Then existing skip logic
    return check_if_agent_should_run(callback_context)


# Create a unified router agent that combines both capabilities
code_pipeline_agent = LlmAgent(
    name='CustomerServiceRouter',
    model=os.environ.get('GOOGLE_CLOUD_LLM_NAME', ''),
    description=description,
    instruction=instructions,
    tools=[
        get_instructions_for_user_motivation,
        lookup_orders_by_phone,
        check_order_status,
        cancel_order,
        verify_return_eligibility,
        create_return,
        # Debug tools (remove in production)
        # debug_show_state,
        # debug_show_phone_lookups,
        # debug_show_orders,
        # debug_raw_state_access,
    ],
    before_agent_callback=_before_agent_callback,
    after_tool_callback=add_instructions_callback,
    #after_agent_callback=after_agent_guardrails,    TODO: Temporarily disabled not compatible
)

# For ADK tools compatibility, the root agent must be named `root_agent`
root_agent = code_pipeline_agent


