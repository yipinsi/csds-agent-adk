"""This module contains the Supervisor for the resolutions bot."""

from disambiguation_agent.agent import disambiguation_agent
from google.adk.agents import LlmAgent
from tools.tools import get_step_by_step_instructions
from utils import read_instructions_from_file

description = """Supervisor agent coordinates between sub agents"""

root_agent = LlmAgent(
    name='supervisor_agent_v001',
    model='gemini-2.0-flash',
    description=description,
    instruction=read_instructions_from_file('./supervisor/instructions.md'),
    sub_agents=[
        disambiguation_agent,
    ],
    tools=[
        get_step_by_step_instructions,
    ],
)
