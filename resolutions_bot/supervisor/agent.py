import os
from google.adk.agents import Agent
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import OpenAPIToolset
from order_view import order_view_agent
from order_modification import order_modification_agent
from returns import returns_agent
from tools import tools_agent
from customer_account import customer_account_agent
from utils import read_instructions_from_file


description = """
The supervisor agent is a specialized agent designed to coordinate between multiple 
sub-agents, each responsible for interacting with different APIs.It is capable of 
performing various operations related to order viewing, order modification, customer 
account management, and returns processing. The agent utilizes the OpenAPI 
specifications of the respective APIs to understand the available endpoints and 
their parameters. By leveraging this knowledge, the agent can effectively communicate 
with the sub-agents and provide accurate responses to user queries. The supervisor 
agent acts as a central hub, ensuring seamless interaction between the sub-agents 
and facilitating efficient API operations. The supervisor agent is designed to 
handle complex queries that may require input from multiple sub-agents. It intelligently 
routes requests to the appropriate sub-agent based on the context and requirements 
of the query. This allows for a more streamlined and efficient process, reducing 
the need for manual intervention and improving overall response times.
"""

root_agent = Agent(
  # TODO inject version name from ci or something
  name="supervisor_agent_v001", 
  # TODO externalize this probs
  model="gemini-2.0-flash",
  description="supervisor agent that coordinates between sub agents",
  instruction=read_instructions_from_file("./supervisor/instructions.md"),
  sub_agents=[
    order_view_agent.root_agent,
    order_modification_agent.root_agent,
    customer_account_agent.root_agent,
    tools_agent.root_agent,
    returns_agent.root_agent,
  ]
)
