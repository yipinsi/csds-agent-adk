import os
from google.adk.agents import Agent
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import OpenAPIToolset
from order_modification.tools import tools
from utils import read_instructions_from_file


description = """
The order modification agent is a specialized agent designed to interact with the Home Depot Order Modification API.
It is capable of performing various operations related to order modifications, such as updating order details, changing delivery addresses, and managing order statuses. The agent utilizes the OpenAPI specification of the Order Modification API to understand the available endpoints and their parameters. By leveraging this knowledge,
the agent can effectively communicate with the API and provide accurate responses to user queries.
"""

root_agent = Agent(
  # TODO inject version name from ci or something
  name="order_modification_agent_v001", 
  # TODO externalize this probs
  model="gemini-2.0-flash",
  description="order modification agent that modifies orders",
  instruction=read_instructions_from_file("./order_view/instructions.md"),
  tools=tools
)
