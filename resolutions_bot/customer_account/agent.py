import os
from google.adk.agents import Agent
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import OpenAPIToolset
from utils import read_instructions_from_file
from utils import get_openapi_schema
from customer_account.tools import tools

description = """
The customer account agent is a specialized agent designed to interact with the Home Depot Customer Account API.
It is capable of performing various operations related to customer accounts, such as retrieving account information, managing addresses, and handling order history. The agent utilizes the OpenAPI specification of the Customer Account API to understand the available endpoints and their parameters. By leveraging this knowledge, 
the agent can effectively communicate with the API and provide accurate responses to user queries.
"""

root_agent = Agent(
  # TODO inject version name from ci or something
  name="customer_account_agent_v00", 
  # TODO externalize this probs
  model="gemini-2.0-flash",
  description=description,
  instruction=read_instructions_from_file("./customer_account/instructions.md"),
  tools=tools
)
