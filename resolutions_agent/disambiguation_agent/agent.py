"""This module contains the disambiguation agent for the resolutions bot."""

from google.adk.agents import Agent
from tools.tools import get_step_by_step_instructions
from utils import read_instructions_from_file

description = """Disambiguation agent that asks questions until a customer's
    goal is clearly stated."""

disambiguation_agent = Agent(
    # TODO inject version name from ci or something
    name='disambiguation_agent_v001',
    # TODO externalize this probs
    model='gemini-2.0-flash',
    description=description,
    instruction=read_instructions_from_file('./supervisor/instructions.md'),
    tools=[get_step_by_step_instructions],
    output_key='task_instructions',
)
