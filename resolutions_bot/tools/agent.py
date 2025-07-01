import os
from google.adk.agents import Agent
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import OpenAPIToolset
from tools.tools import tools
from utils import read_instructions_from_file

root_agent = Agent(
  # TODO inject version name from ci or something
  name="tools_agent_v001", 
  # TODO externalize this probs
  model="gemini-2.0-flash",
  description="agent for working with tools api",
  instruction=read_instructions_from_file("./tools/instructions.md"),
  tools=tools
)
