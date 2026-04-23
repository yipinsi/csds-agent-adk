import os
import logging
import time

from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.apps import App
from google.adk.plugins import ReflectAndRetryToolPlugin
from google.adk.sessions import InMemorySessionService, BaseSessionService, Session
from google.adk.events import Event, EventActions
from google.genai import types
from collections import deque, OrderedDict
from langchain_core.messages.utils import messages_from_dict
from langchain_core.tracers.langchain import wait_for_all_tracers

from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantInput import MagicApronAssistantInput
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import (
    AsyncUtilsTasks,
)
from com.homedepot.magic_apron_assistant.agents.common.tools import GenerateQuestions
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    NUM_VERSION
)
from com.homedepot.magic_apron_assistant.utils.database_utils.BigTableUtils import BigTableUtils
from com.homedepot.magic_apron_assistant.agents.common.utils.BigTableSessionServices import BigTableSessionService
from com.homedepot.magic_apron_assistant.agents.router_agent.RouterAgent import create_router_agent
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.utils.audit_utils.AdkAuditPlugin import AdkAuditPlugin
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantOutput import MagicApronAssistantOutput

# Constants for user and session
DEFAULT_USER_ID = "user1"
DEFAULT_SESSION_ID = "session1"
APP_NAME = "adk_router_agent"


logger = logging.getLogger(__name__)

class RouterAgentService:
    """Service for managing router agent operations with persistent sessions."""

    def __init__(self):
        pass

    @staticmethod
    def create_session_service() -> BaseSessionService:
        """
        Creates and returns a BigTableSessionService for persistent storage.
        This service is shared across all agents for consistent session management.
        """
        session_service = BigTableSessionService()
        logger.info(f"[RouterAgentService] Created {type(session_service).__name__}")
        return session_service

    @staticmethod
    async def get_or_create_session(
        app_name: str, 
        user_id: str, 
        session_id: str, 
        session_service: BaseSessionService
    ) -> Session:
        """
        Gets an existing session or creates a new one with initial state.
        
        Args:
            app_name: Application name
            user_id: User identifier
            session_id: Session identifier
            session_service: The session service to use
            
        Returns:
            Session object

        Raises:
            MagicApronException: If session creation fails after retrieval failure
        """
        start_time = time.time()
        
        try:
            session = await session_service.get_session(
                app_name=app_name, 
                user_id=user_id, 
                session_id=session_id
            )
            if session:
                latency = (time.time() - start_time) * 1000
                logger.info(f"[RouterAgentService] get_or_create_session with session_id {session_id} took {latency:.2f}ms")
                return session
        except Exception as e:
            logger.warning(f"[RouterAgentService] Error getting session: {e}")

        # Create new session with initial state
        try:
            logger.info(f"[RouterAgentService] Creating new session {session_id}")
            session = await session_service.create_session(
                app_name=app_name,
                user_id=user_id,
                session_id=session_id,
                state={
                    "chat_history": [],
                    "final_output": {},
                    "intent": ""
                }
            )

            latency = (time.time() - start_time) * 1000
            logger.info(f"[RouterAgentService] get_or_create_session with session_id {session_id} took {latency:.2f}ms")
            return session
        except Exception as e:
            raise MagicApronException(
                message=f"Failed to create session {session_id}: {str(e)}"
            )

    @staticmethod
    async def create_runner(
        app_name: str, 
        model_name: str, 
        session_service: BaseSessionService
    ) -> Runner:
        """
        Creates a runner with the router agent.
        IMPORTANT: Passes session_service to create_router_agent so paint agent can share it.
        
        Args:
            app_name: Application name
            model_name: Model identifier
            session_service: Session service to share across agents
            
        Returns:
            Configured Runner instance

        Raises:
            MagicApronException: If runner creation fails
        """
        try:
            logger.info(f"[RouterAgentService] Creating runner with model={model_name}")

            app = App(
                name=app_name,
                root_agent= create_router_agent(
                    model_name=model_name,
                    session_service=session_service  # Pass to router agent
                ),
                plugins=[AdkAuditPlugin(), ReflectAndRetryToolPlugin(max_retries=3)]
            )

            return Runner(
                app = app,
                session_service=session_service
            )
        except Exception as e:
            raise MagicApronException(
                message=f"Failed to create router agent runner: {str(e)}"
            )

    @staticmethod
    async def execute_runner(
        user_question: str,
        runner: Runner,
        session_id: str,
        user_id: str,
        session: Session = None,
    ):
        """
        Executes the router agent runner and processes the response.
        
        Args:
            validated_input_data: Validated input data
            runner: The runner to execute
            session_id: Session identifier
            user_id: User identifier
            session: Current session object (optional, for conversation history)
            
        Returns:
            Tuple of (final_response, tools_called)

        Raises:
            MagicApronException: If runner execution fails
        """
        final_response_text: str | None = None
        last_tool_structured_result: dict | None = None
        tools_called = []
        
        # Patterns that indicate the LLM outputted code instead of calling a tool
        # This is a known Gemini bug where it hallucinates Python-style function calls
        CODE_OUTPUT_PATTERNS = [
            "tool_code",
            "default_api.",
            "print(default_api",
            "```python",
            "```tool_code",
        ]

        try:

            # Simply pass the JSON payload as the message
            message = types.Content(role="user", parts=[types.Part(text=user_question)])

            logger.info(f"[RouterAgentService] Executing runner for session {session_id}")

            # Check what tools the runner's agent has
            if hasattr(runner, 'agent') and hasattr(runner.agent, 'tools'):
                logger.info(f"[RouterAgentService] Agent has {len(runner.agent.tools)} tools available")
                for i, tool in enumerate(runner.agent.tools):
                    tool_name = getattr(tool, 'name', str(type(tool).__name__))
                    logger.info(f"[RouterAgentService] Tool[{i}]: {tool_name}")
            else:
                logger.error(f"[RouterAgentService] Agent has no tools or tools not accessible!")

            async for event in runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=message
            ):
                # Track tool invocations
                if event.get_function_calls():
                    function_calls = event.get_function_calls()
                    tools_called.extend(function_calls)
                    logger.info(f"[RouterAgentService] Tools called: {[fc.name for fc in function_calls]}")

                # Capture tool responses (prefer structured results)
                if event.get_function_responses():
                    for resp in event.get_function_responses():
                        try:
                            r = resp.response
                            if isinstance(r, dict):
                                last_tool_structured_result = r
                                logger.info(f"[RouterAgentService] Captured structured tool result")
                        except Exception as e:
                            logger.warning(f"[RouterAgentService] Error processing tool response: {e}")

                # Capture model's final text response
                if event.is_final_response():
                    if event.content and event.content.parts:
                        text_parts = [
                            getattr(p, "text", None)
                            for p in event.content.parts
                            if getattr(p, "text", None)
                        ]
                        if text_parts:
                            final_response_text = " ".join(text_parts).strip()
                            logger.info(f"[RouterAgentService] Final response captured: '{final_response_text[:100]}...'")
                        else:
                            logger.warning(f"[RouterAgentService] Final response has no text parts")
                    else:
                        logger.warning(f"[RouterAgentService] Final response has no content")

        except MagicApronException:
            # Re-raise MagicApronException as-is
            raise
        except Exception as e:
            raise MagicApronException(
                message=f"Router agent execution failed for session {session_id}: {str(e)}"
            )

        # Fallback to tool result if no final response
        if not final_response_text and last_tool_structured_result is not None:
            # Try multiple keys for the fallback message - tools may return result, message, or error
            final_response_text = (
                last_tool_structured_result.get("result") 
                or last_tool_structured_result.get("message")
                or last_tool_structured_result.get("error")
            )
            if final_response_text:
                logger.info(f"[RouterAgentService] Using tool result as fallback: '{final_response_text[:100]}...'")
            else:
                logger.warning(f"[RouterAgentService] Tool result has no usable message key")

        result = final_response_text or "Sorry, I am unable to process your request at this time."
        
        # Sanitize response: detect and handle LLM outputting code instead of calling tools
        # This is a known Gemini bug where it hallucinates Python-style function calls
        if final_response_text:
            for pattern in CODE_OUTPUT_PATTERNS:
                if pattern in final_response_text.lower():
                    logger.warning(
                        f"[RouterAgentService] Detected code output in response (pattern: '{pattern}'): "
                        f"'{final_response_text[:150]}...'"
                    )
                    # Replace with a user-friendly error message
                    result = (
                        "I encountered an issue while trying to process your request. "
                        "Please try again, or rephrase your question."
                    )
                    break
        
        return result, tools_called

    @staticmethod
    async def finalize_session_state(
        session_service: BaseSessionService,
        user_id: str,
        session_id: str,
        user_question: str,
        ai_response: str
    ):
        """
        Finalizes the session state after agent execution completes.
        Removes transient data, resets display flags, and persists the cleaned state.
        
        Args:
            session_service: Session service to use
            user_id: User identifier
            session_id: Session identifier
            user_question: The user's question
            ai_response: The AI's response
        """
        try:
            session = await session_service.get_session(
                app_name=APP_NAME, 
                user_id=user_id, 
                session_id=session_id
            )
            if not session:
                logger.warning(f"[RouterAgentService] Session {session_id} not found for history update")
                return

            # Reset one-time display flags (colors/products remain in state for agent context)
            flags_to_reset = session.state.get('_flags_to_reset', {})
            if flags_to_reset.get('new_color_recommendations'):
                session.state['new_color_recommendations_flag'] = False
                logger.info("[RouterAgentService] Reset new_color_recommendations_flag to False")
            if flags_to_reset.get('new_product_lists'):
                session.state['new_product_lists_flag'] = False
                logger.info("[RouterAgentService] Reset new_product_lists_flag to False")
            if flags_to_reset.get('visualization'):
                session.state['visualization_flag'] = False
                logger.info("[RouterAgentService] Reset visualization_flag to False")
            
            # Always clear turn-specific markers (never should persist between turns)
            if flags_to_reset.get('visualization_called_this_turn'):
                session.state.pop('_visualization_called_this_turn', None)
                logger.info("[RouterAgentService] Cleared _visualization_called_this_turn marker")
            
            # Also clear _requires_visualization - it's a turn-only flag that triggers forced visualization
            # If not cleared, it causes unwanted visualization on subsequent turns (e.g., shopping requests)
            session.state.pop('_requires_visualization', None)
            logger.info("[RouterAgentService] Cleared _requires_visualization marker")

            # Remove large/transient objects that shouldn't persist
            session.state.pop('final_output', None)
            session.state.pop('intent', None)
            session.state.pop('search_results', None)
            session.state.pop('chat_history', None)
            session.state.pop('_paint_context_output', None)
            session.state.pop('_flags_to_reset', None)

            # Persist the cleaned state with flag resets
            await session_service.append_event(
                session,
                Event(
                    invocation_id="finalize_session_state",
                    author="system",
                    actions=EventActions(state_delta=session.state),
                )
            )
            logger.info(f"[RouterAgentService] Finalized session state")
        except Exception as e:
            logger.error(f"[RouterAgentService] Error updating session history: {e}", exc_info=True)

    @staticmethod
    async def run_router_agent(
        validated_input_data: MagicApronAssistantInput, 
        model_name: str
    ):
        """
        Main entry point for running the router agent.
        
        Args:
            validated_input_data: Validated input data
            model_name: Model identifier
            
        Returns:
            Tuple of (final_output, intent)
        """
        # Initialize session service (shared across all agents)
        session_service = RouterAgentService.create_session_service()
        final_output = {}
        intent = []

        try:
            # Extract user context from input
            page_type = validated_input_data.pageContext.pageType if validated_input_data.pageContext else ""
            session_id = (
                validated_input_data.userContext.sessionId 
                if validated_input_data.userContext 
                else DEFAULT_SESSION_ID
            )
            user_id = (
                validated_input_data.userContext.userIdentities.mcvisId
                if (validated_input_data.userContext and validated_input_data.userContext.userIdentities)
                else DEFAULT_USER_ID
            )
            user_question = (
                validated_input_data.questionContext.userQuestion 
                if validated_input_data.questionContext 
                else ""
            )

            logger.info(f"[RouterAgentService] Processing request for user={user_id}, session={session_id}")

            # Get or create session
            session = await RouterAgentService.get_or_create_session(
                APP_NAME, user_id, session_id, session_service
            )

            # Clear stale transient state from previous requests to prevent bugs
            # where old paint context could be mistakenly used for non-paint requests
            session.state.pop('_paint_context_output', None)
            session.state.pop('_flags_to_reset', None)
            session.state.pop('product_lists', None)  # Clear to prevent concatenation across requests

            # Prepare request JSON for state
            request_json = validated_input_data.model_dump_json() # Serializable dict for ADK BT write
            
            # Pass request_json and parent_session_id to session state
            session.state["request_json"] = request_json
            session.state["_parent_session_id"] = session_id
            session.state["intent"] = intent
            await session_service.append_event(
                session,
                Event(
                    invocation_id="update_request_context",
                    author="system",
                    actions=EventActions(state_delta=session.state),
                )
            )

            # Async tasks for parallel processing
            tasks = {}

            # Router agent execution
            if user_question:
                # Create runner (passes session_service to router agent)
                runner = await RouterAgentService.create_runner(
                    APP_NAME, model_name, session_service
                )
                
                tasks["router_agent"] = AsyncUtilsTasks.run_async_task(
                    RouterAgentService.execute_runner(
                        user_question=user_question,
                        runner=runner,
                        session_id=session_id,
                        user_id=user_id,
                        session=session,
                    )
                )
            
            # Suggested questions generation
            if validated_input_data.suggestedQuestions:
                tasks["suggested_questions"] = AsyncUtilsTasks.run_async_task(
                    GenerateQuestions.generate_suggested_questions(
                        validated_input_data, page_type, model_name
                    )
                )

            # Run tasks concurrently
            task_results = await AsyncUtilsTasks.run_async_tasks(list(tasks.values()))
            
            # Assign results
            results = {key: value for key, value in zip(tasks.keys(), task_results)}

            # Extract suggested questions (if requested)
            suggested_questions, suggested_metadata = (
                results["suggested_questions"]
                if validated_input_data.suggestedQuestions
                else ([], {})
            )

            # Extract router agent response
            router_agent_response = (
                results["router_agent"]
                if user_question
                else ("", [])  # (results_text, tools_called)
            )

            # Exception handling for tasks
            if isinstance(suggested_questions, Exception):
                logger.error(
                    ExceptionHandlingUtils.format_traceback(
                        suggested_questions, "Error in generating suggested questions:"
                    )
                )
                # Don't raise - use empty suggested questions as fallback
                suggested_questions = []
                suggested_metadata = {}

            if isinstance(router_agent_response, Exception):
                # Log the error
                logger.exception(
                    ExceptionHandlingUtils.format_traceback(
                        router_agent_response, "Error in router agent execution:"
                    )
                )
                raise router_agent_response

            # Unpack router agent response
            results_text, tools_called = router_agent_response
            logger.info(f"[RouterAgentService] Runner execution completed. Tools called: {[t.name for t in tools_called] if tools_called else 'NONE'}")

            # Refresh session to get latest state
            session = await session_service.get_session(
                app_name=APP_NAME, 
                user_id=user_id, 
                session_id=session_id
            )
            
            # Check if paint agent was invoked via sub-agent delegation
            paint_context = session.state.get('_paint_context_output')
            
            if any(tool.name == "transfer_to_agent" for tool in tools_called) and paint_context:
                # Paint agent response
                logger.info("[RouterAgentService] Paint agent was invoked, building paint response")
                final_output, intent = await DataFormatUtils.construct_paint_response(
                    answer=results_text,
                    validated_input_data=validated_input_data,
                    model_name=model_name,
                    paint_context=paint_context,
                    session_state=dict(session.state),
                )

            elif any(tool.name == "transfer_to_agent" for tool in tools_called):
                # Other sub-agent (non-paint) response
                # Format search product card if product search tool was called
                # Extracts product IDs from markdown and calls ground_product_ids
                final_output, intent = await DataFormatUtils.construct_final_response_adk(
                    results=results_text,
                    validated_input_data=validated_input_data,
                    session_state=session.state,
                    model_name=model_name,
                    suggested_questions=suggested_questions,
                    suggested_metadata=suggested_metadata
                )

            else:
                logger.warning(f"[RouterAgentService] No subagent was invoked by the router agent, user question: {user_question}")
                # No subagent called - use fallback response
                fallback_response_no_tools = "Sorry, I am unable to process your request at this time."
                final_output = DataFormatUtils.construct_final_response(fallback_response_no_tools, validated_input_data, model_name)
                intent = session.state['intent']
            
            # Finalize session state
            await RouterAgentService.finalize_session_state(
                session_service, 
                user_id, 
                session_id, 
                user_question,
                final_output.get("responseSummary", {}).get("summaryAnswer", str(results))
            )

            # Ensure intent has a value - default to "generic" if empty
            if not intent:
                intent = [Constants.INTENT_GENERIC]

        except MagicApronException as e:
            # Log the MagicApronException with its error code and re-raise for resource layer to handle
            logger.error(
                f"[RouterAgentService] MagicApronException in run_router_agent: "
                f"message={e.message}",
                exc_info=True
            )
            # Re-raise so the resource layer can handle it properly
            raise

        except Exception as e:
            # Wrap unexpected exceptions in MagicApronException and re-raise
            logger.exception("Error in run_router_agent:", exc_info=True)
            raise MagicApronException(
                message=f"Unexpected error in router agent: {str(e)}"
            ) from e

        return final_output, intent