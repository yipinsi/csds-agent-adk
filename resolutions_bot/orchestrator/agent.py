"""This module contains the orchestrator for the resolutions bot."""

from google.adk.agents import Agent
from utils import read_instructions_from_file

description = """Orchestrator agent that asks questions until a customers goal
  is clearly stated. Once the goal is clear, the agent coordinates between sub
  agents"""

root_agent = Agent(
    # TODO inject version name from ci or something
    name='supervisor_agent_v001',
    # TODO externalize this probs
    model='gemini-2.0-flash',
    description=description,
    instruction=read_instructions_from_file('./supervisor/instructions.md'),
    # sub_agents=[
    #   order_view_agent.root_agent,
    #   order_modification_agent.root_agent,
    #   customer_account_agent.root_agent,
    #   tools_agent.root_agent,
    #   returns_agent.root_agent,
    # ]
)
