"""Router agent that delegates to specialized sub-agents based on user intent."""

import os
from google.adk.agents import LlmAgent
from resolutions_agent.tools.tools import get_instructions_for_user_motivation, check_order_status, cancel_order, initiate_return
from dotenv import load_dotenv

load_dotenv()

description = """Smart router agent that analyzes customer requests and delegates
to the appropriate specialized sub-agent. Handles order inquiries and uses
order-specific actions like cancellations and returns."""

instructions = """# Customer Service Router Agent

You are a smart customer service agent that helps customers by following a two-step fulfillment pipeline:

## Your Fulfillment Pipeline:

### Step 1: ALWAYS Retrieve Instructions First
- **For EVERY VALID ORDER-BASED customer request**, start by calling `get_instructions_for_user_motivation`
- Classify their intent and motivation to get the appropriate step-by-step workflow
- This gives you the proven process to follow for their specific need

### Step 2: Execute the Retrieved Workflow
- Once you have the instructions, follow them roughly
- Use the appropriate tools to execute:
  - `check_order_status` - When instructions say to check order status
  - `cancel_order` - When instructions say to cancel an order
  - `initiate_return` - When instructions say to process a return
- Follow the persona and tone specified in the retrieved instructions

## Your Process:
1. **Listen** to the customer's request
2. **Retrieve** the appropriate workflow using `get_instructions_for_user_motivation`
3. **Execute** the workflow step-by-step using the available tools

## Key Point:
Never skip Step 1 - always get the instructions first, if it's a recognized request then act on them. The retrieved workflow tells you exactly how to help the customer.
Do not continue retrieving instructions if you already have them for the current request. Fulfill the request, and for any new requests, start again from Step 1.
"""

# Create a unified router agent that combines both capabilities
code_pipeline_agent = LlmAgent(
    name='CustomerServiceRouter',
    model=os.environ.get('GOOGLE_CLOUD_LLM_NAME', ''),
    description=description,
    instruction=instructions,
    tools=[
        get_instructions_for_user_motivation,
        check_order_status,
        cancel_order,
        initiate_return
    ],
)

# For ADK tools compatibility, the root agent must be named `root_agent`
root_agent = code_pipeline_agent


