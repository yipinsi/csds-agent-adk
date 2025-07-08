"""Custom orchestrator agent for handling complex workflows."""

import logging
from collections.abc import AsyncGenerator

from google.adk.agents import BaseAgent, LlmAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from order_resolution.agent import order_resolver
from typing_extensions import override

from resolutions_agent.agent import resolutions_agent

# ruff: noqa: E501

# --- Configure Logging ---
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class CustomOrchestratorAgent(BaseAgent):
    """Custom orchestrator with conditional logic.

    This agent calls a agent to retrieve step-by-step instructions for resolving
    customer input from a RAG corpus, that information is then passed to a
    second agent that executes the instructions and returns the result.
    """

    # --- Field Declarations for Pydantic ---
    resolutions_agent: LlmAgent
    order_resolver: LlmAgent

    # model_config allows setting Pydantic configurations if needed
    model_config = {'arbitrary_types_allowed': True}

    def __init__(
        self,
        name: str,
        resolutions_agent: LlmAgent,
        order_resolver: LlmAgent,
    ):
        """Initialize the custom orchestrator agent.

        Args:
            name (str): Name of the agent.
            resolutions_agent (LlmAgent): Agent to retrieve instructions.
            order_resolver (LlmAgent): Agent to execute the instructions.
        """
        super().__init__(
            name=name,
            resolutions_agent=resolutions_agent,  # type: ignore
            order_resolver=order_resolver,  # type: ignore
            sub_agents=[resolutions_agent, order_resolver],  # type: ignore
        )

    @override
    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        """Implements the custom orchestration logic."""
        logger.info(f'[{self.name}] Starting workflow.')

        # Check if instructions have been generated
        if (
            'instructions' not in ctx.session.state
            or not ctx.session.state['instructions']
        ):
            logger.info(
                f'[{self.name}] No instructions found. Use resolutions_agent to retrieve them.'
            )

            # 1. Retrieve instructions using the resolutions_agent
            async for event in self.resolutions_agent.run_async(ctx):
                logger.info(
                    f'[{self.name}] Event from resolutions_agent: {event.model_dump_json(indent=2, exclude_none=True)}'
                )
                logger.info(
                    f'[{self.name}] Current Instructions: {ctx.session.state["instructions"]}'
                )
                yield event
        else:
            logger.info(
                f'[{self.name}] Current Instructions: {ctx.session.state["instructions"]}'
            )

            # 2. Execute the instructions using the order_resolver agent
            async for event in self.order_resolver.run_async(ctx):
                logger.info(
                    f'[{self.name}] Event from order_resolver: {event.model_dump_json(indent=2, exclude_none=True)}'
                )
                yield event

        logger.info(f'[{self.name}] Workflow finished.')


# --- Create the custom agent instance ---
root_agent = CustomOrchestratorAgent(
    name='resolutions_orchestrator_agent',
    resolutions_agent=resolutions_agent,
    order_resolver=order_resolver,
)
