import os
from google.adk.agents import Agent
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import OpenAPIToolset
from returns.tools import tools
from utils import read_instructions_from_file


description = """
Returns Agent is a specialized agent designed to interact with the Home Depot 
Returns API. It is capable of performing various operations related to returns, 
such as processing return requests, managing return statuses, and handling return 
history. The agent utilizes the OpenAPI specification of the Returns API to 
understand the available endpoints and their parameters. By leveraging this knowledge,
the agent can effectively communicate with the API and provide accurate responses 
to user queries. 
"""

root_agent = Agent(
  # TODO inject version name from ci or something
  name="returns_agent_v001", 
  # TODO externalize this probs
  model="gemini-2.0-flash",
  description="returns agent that reprocesses returns",
  instruction=read_instructions_from_file("./returns/instructions.md"),
  tools=tools
)
