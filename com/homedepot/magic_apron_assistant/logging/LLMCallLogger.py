import contextvars
import sys
import traceback
import uuid
from uuid import UUID
import weakref
import logging
from typing import Any, Dict, List, Optional
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.agents import AgentAction, AgentFinish


from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils

logger = logging.getLogger(__name__)


class LLMCallLogger(BaseCallbackHandler):
    """Logging LLM calls using callbacks for Langchain Agents.

    Uses contextvars for task/coroutine scope to maintain request context.
    """

    # Context variable to store request context
    _request_context_var = contextvars.ContextVar('llm_request_context', default=None)

    class LLMCallLogRequestContext:
        """Store request-specific data within the current task/coroutine scope."""

        def __init__(self):
            self.current_run_id = None
            self.current_prompt = None
            self.current_messages = []
            self.parent_runs = {}
            self.request_id = str(uuid.uuid4())
            self.chain_starts = 0
            self.chain_inputs = {}
            self.model_name = "unknown_model"


    def __init__(self, model_name="unknown", log_parent_only=True):
        super().__init__()
        self.log_parent_only = log_parent_only

        # Initialize request context for this instance
        self._initialize_context()


    def log_llm_call(self, model_name, caller_name, context="", prompt_text="",
                     is_tool=False):
        """
        Log LLM call details in the specified format: model_name, input_variable
        """

        # Ensure model_name is not None
        model_name = model_name or "unknown_model"

        # Ensure caller_name is not None
        caller_name = caller_name or "unknown_caller"

        # Ensure context and prompt_text are strings
        context = str(context) if context is not None else ""
        prompt_text = str(prompt_text) if prompt_text is not None else ""

        # Log in the required format: model_name, input_variable
        prefix_str = "Tool_Call_Request" if is_tool else "LLM_Call_Request"

        try:
            logger.info(
                f": {prefix_str}: {context}, {caller_name} - {'' if is_tool else model_name} | {prompt_text}")
        except Exception as e:
            logger.error(f"Error logging LLM call| {prefix_str}: LLM call with caller {caller_name}: {str(e)}")


    def _initialize_context(self):
        """Initialize or get the request context for the current task."""
        context = self._request_context_var.get()
        if context is None:
            # Create a new context for this task
            context = self.LLMCallLogRequestContext()
            self._request_context_var.set(context)

    def _get_context(self):
        """Get or create request context for the current coroutine."""
        context = self._request_context_var.get()
        if context is None:
            context = self.LLMCallLogRequestContext()
            self._request_context_var.set(context)
        return context


    def on_chat_model_start(
            self, serialized: Dict[str, Any], messages: List[List[Any]], **kwargs: Any
    ) -> None:
        """Called when a chat model starts processing with message prompts."""
        try:
            context = self._get_context()
            model_name = "unknown_model"
            # Update model name if available in serialized
            if serialized and isinstance(serialized, dict):
                model_name_in_kwargs = serialized.get("kwargs", {}).get("model_name")
                if model_name_in_kwargs:
                    model_name = model_name_in_kwargs

            if model_name == "unknown_model":
                model_name = kwargs.get("metadata", {}).get("model_name", "unknown_model")

            chat_model_type = kwargs.get("name", "") if kwargs else "unknown_chat_type"
            current_run_id = kwargs.get("run_id")
            parent_run_id = kwargs.get("parent_run_id")

            caller_info = ""
            metadata = kwargs and kwargs.get("metadata", {})
            if metadata and isinstance(metadata, dict):
                # Extract caller info from metadata if available
                caller_info = metadata.get("caller_info", "")

            source = kwargs.get("metadata", {}).get("source", "unknown")

            if "agent" in source and parent_run_id:

                # Flatten messages first
                flat_messages = self._flatten_messages(messages)

                if flat_messages:
                    # Check for tool messages which indicate we're in a tool response phase
                    has_tool_messages = any(
                        msg.__class__.__name__ == "ToolMessage"
                        for msg in flat_messages
                    )

                    # Check for AIMessage with function_call, which indicates a tool selection
                    has_tool_call = any(
                        (msg.__class__.__name__ == "AIMessage" or msg.__class__.__name__ == "AIMessageChunk") and
                        msg.additional_kwargs.get("function_call") is not None
                        for msg in flat_messages
                    )

                    # Examine the most recent human message to check if this is the initial query
                    human_msgs = [msg for msg in flat_messages if msg.__class__.__name__ == "HumanMessage"]
                    is_initial_query = len(human_msgs) == 1 and not has_tool_messages

                    # Determine context based on message structure
                    if has_tool_messages and not has_tool_call:
                        # If we have tool messages but no new tool calls, it's likely a final answer
                        context = "agent_final_answer"
                    elif is_initial_query:
                        # If this is the initial human query with no tool messages yet
                        context = "agent_initial_query"
                    elif has_tool_call or (not has_tool_messages and not is_initial_query):
                        # If we have a tool call or we're in a follow-up without tool messages
                        context = "agent_tool_selection_final_response"

                    # Get message summary based on context
                    message_summary = self._get_message_summary(messages, context)

                    cleaned_summary_text = message_summary
                    if '`' in cleaned_summary_text or '\n' in cleaned_summary_text or '\r' in cleaned_summary_text:
                        cleaned_summary_text = cleaned_summary_text.replace('`', '').replace('\n', '').replace('\r', '')

                    log_entry = f"Model: {model_name}, Parent/RunID: {parent_run_id}|{current_run_id}, Context: chat_messages, Messages: {cleaned_summary_text}"

                    try:
                       self.log_llm_call(
                            model_name,  caller_name=f"[{caller_info}|{chat_model_type}], [ParRunID_{parent_run_id}|{current_run_id}]",
                            context=f"{source}_{context}_chat_messages",
                            prompt_text=cleaned_summary_text
                        )
                    except (NameError, AttributeError):
                        logger.info(log_entry)


        except Exception as e:
            logger.error(f"Error in on_chat_model_start: {ExceptionHandlingUtils.format_traceback(str(e))}")


    def on_llm_error(self, error: Exception, **kwargs: Any) -> None:
        """Record LLM errors."""
        try:
            context = self._get_context()
            model_name = kwargs and kwargs.get("metadata", {}).get("model_name", "unknown_model")
            log_entry = f"Model: {model_name}, Error: {str(error)}"
            logger.error(log_entry)
        except Exception as e:
            logger.error(f"Error in on_llm_error: {ExceptionHandlingUtils.format_traceback(str(e))}")


    def on_agent_action(self, action: AgentAction, **kwargs: Any) -> Any:
        """Called when an agent decides to use a tool - capture the reasoning process."""
        try:
            context = self._get_context()
            model_name = context.model_name
            if model_name == "unknown_model":
                model_name = kwargs.get("metadata", {}).get("model_name", "unknown_model")
            source = kwargs.get("metadata", {}).get("source", "unknown")
            # log this to see tools called
            if hasattr(action, 'log') and action.log:
                cleaned_tool = getattr(action, 'tool', 'unknown')
                cleaned_msg = getattr(action, 'log', 'unknown')
                if '`' in cleaned_tool or '\n' in cleaned_tool or '\r' in cleaned_tool:
                    cleaned_tool = cleaned_tool.replace('`', '').replace('\n', '').replace('\r', '')
                if '`' in cleaned_msg or '\n' in cleaned_msg or '\r' in cleaned_msg:
                    cleaned_msg = cleaned_msg.replace('`', '').replace('\n', '').replace('\r', '')

                try:
                    self.log_llm_call(
                        'tool_step',  caller_name="on_agent_action",
                        context=f"agent_reasoning_tool_selection",
                        prompt_text=f"Tool: {cleaned_tool}, Reasoning: {cleaned_msg}",
                        is_tool=True
                    )
                except (NameError, AttributeError) as e:
                    logger.warning(f"error logging agent action: {str(e)}")
        except Exception as e:
            logger.error(f"Error in on_chat_model_start: {ExceptionHandlingUtils.format_traceback(str(e))}")



    def on_chain_start(
            self, serialized: Dict[str, Any], inputs: Dict[str, Any], **kwargs: Any
    ) -> None:
        try:

            context = self._get_context()
            model_name = context.model_name
            if model_name == "unknown_model":
                model_name = kwargs.get("metadata", {}).get("model_name", "unknown_model")

            run_id = kwargs.get("run_id", f"chain_{uuid.uuid4()}")
            source = kwargs.get("metadata", {}).get("source", "unknown")

            chain_type = kwargs.get("name", "") if kwargs else "unknown_chain"
            parent_run_id = kwargs.get("parent_run_id", None)
            is_agent = "agent" in source

            caller_info = ""
            metadata = kwargs.get("metadata", {})
            if metadata and isinstance(metadata, dict):
                # Extract caller info from metadata if available
                caller_info = metadata.get("caller_info", "")

            if chain_type == "ChatPromptTemplate" or source == 'agent_executor':
                # Skip logging for ChatPromptTemplate
                # this comes after the inital call to the modelchain
                # skip logging the initial input vars for agent executor as we need the point on entry for the 'on_chat_model_start'
                # and not the chain start, for getting the tool selection , final tool output response parsing from the agent executor
                return

            if inputs:

                # Define keys to exclude
                EXCLUDE_KEYS = {"chat_history", "history", "product_pdf_chunks"}

                # Defensively handle inputs
                filtered_inputs = {}
                if inputs is not None and isinstance(inputs, dict):
                    filtered_inputs = {
                        k: v for k, v in inputs.items()
                        if k not in EXCLUDE_KEYS
                    }
                else:
                    # Handle case where inputs is not a dictionary
                    print("Warning: on_chain_start_inputs is not a dictionary or is None")
                    filtered_inputs = {}

                # Construct the input string with safe handling
                inputs_str = ""
                if filtered_inputs:
                    try:
                        inputs_str = ", ".join([
                            f"{k}: {str(v)[:100] + '...' if len(str(v)) > 100 else str(v)}"
                            for k, v in filtered_inputs.items()
                            if v is not None  # Skip None values
                        ])
                    except Exception as e:
                        print(f"Error formatting inputs: {e}")
                        inputs_str = "Error formatting inputs"

                cleaned_input_str = inputs_str
                if '`' in cleaned_input_str or '\n' in cleaned_input_str or '\r' in cleaned_input_str:
                    cleaned_input_str = cleaned_input_str.replace('`', '').replace('\n', '').replace('\r', '')

                log_entry = f"Model: {model_name}, Parent/RunID: {parent_run_id}|{run_id}, Chain Start ({chain_type}): {cleaned_input_str}"

                try:
                    self.log_llm_call(
                        model_name, caller_name=f"[{caller_info}|{chain_type}], [ParRunID_{parent_run_id}|{run_id}]",
                        context=f"{source}_chain_start",
                        prompt_text=f"{cleaned_input_str}"
                    )
                except (NameError, AttributeError):
                    # Fallback to standard logging
                    logger.info(log_entry)
        except Exception as e:
            logger.error(f"Error in on_chat_model_start: {ExceptionHandlingUtils.format_traceback(str(e))}")

    def on_llm_end(self, response, **kwargs):
        try:
            # Log in the required format
            prefix_str = "LLM_Call_Response"
            context = ""
            caller_info = ""
            chat_model_type = kwargs.get("name", "") if kwargs else "unknown_chat_type"
            metadata = kwargs.get("metadata", {})
            if metadata and isinstance(metadata, dict):
                # Extract caller info from metadata if available
                caller_info = metadata.get("caller_info", "")

            current_run_id = kwargs.get("run_id")
            parent_run_id = kwargs.get("parent_run_id")

            # Get tokens from response
            generations = getattr(response, "generations", None) or []
            chat_generation = response.generations[0][0] if generations and generations[0] else None
            if not chat_generation:
                logger.warning("No ChatGeneration found in response")
                return

            ai_msg = getattr(chat_generation, "message", {})
            usage_metadata = getattr(ai_msg, "usage_metadata", {})
            input_tokens = usage_metadata.get("input_tokens", None)
            output_tokens = usage_metadata.get("output_tokens", None)
            thinking_tokens = usage_metadata.get("output_token_details", {}).get("reasoning", None)

            finish_reason = ""
            model_name = "unknown_model"
            try:
                response_metadata = getattr(ai_msg, "response_metadata", {})
                finish_reason = response_metadata.get("finish_reason", "")
                model_name = response_metadata.get("model_name")
            except Exception as e:
                logger.error(f"Error logging LLM call: Failed to parse response_metadata from response: {str(e)}")

            logger.info(
                f": {prefix_str}: {context}, [{caller_info}|{chat_model_type}], [ParRunID_{parent_run_id}|{current_run_id}] - {model_name} | input_tokens: {input_tokens}, output_tokens: {output_tokens}, thinking_tokens: {thinking_tokens}, finish_reason: {finish_reason}")
        except Exception as e:
            logger.error(f"Error logging LLM call: Failed to parse usage_metadata from response: {str(e)}")

    def _flatten_messages(self, messages):
        """Flatten a potentially nested message array"""
        flattened = []
        if not messages:
            return flattened

        # Handle different message structures
        for item in messages:
            if isinstance(item, list):
                # If it's a nested list, recursively flatten it
                flattened.extend(self._flatten_messages(item))
            else:
                # Otherwise add the message directly
                flattened.append(item)

        return flattened

    def _get_message_summary(self, messages, context_type):
        """Extract a relevant message summary based on context type"""

        # Flatten the messages first
        flat_messages = self._flatten_messages(messages)

        if not flat_messages:
            return "No messages"

        # Get a summary based on context type
        if context_type == "agent_final_answer":
            # For final answer, get the last human message and any tool messages
            tool_contents = [
                msg.content for msg in flat_messages
                if msg.__class__.__name__ == "ToolMessage"
            ]
            # Prioritize tool message content if available
            if tool_contents:
                summary = tool_contents[-1]
            else:
                # Otherwise get the last human message
                human_msgs = [msg for msg in flat_messages if msg.__class__.__name__ == "HumanMessage"]
                summary = human_msgs[-1].content if human_msgs else "No human message"

        elif context_type == "agent_tool_selection_final_response":
            # For tool selection, get the last human message
            human_msgs = [msg for msg in flat_messages if msg.__class__.__name__ == "HumanMessage"]
            summary = human_msgs[-1].content if human_msgs else "No human message"

        elif context_type == "agent_initial_query":
            # For initial query, get the first human message
            human_msgs = [msg for msg in flat_messages if msg.__class__.__name__ == "HumanMessage"]
            summary = human_msgs[0].content if human_msgs else "No human message"

        else:  # direct_llm or unknown
            # For direct LLM or unknown, get the last message of any type
            summary = flat_messages[-1].content if hasattr(flat_messages[-1], 'content') else str(messages[-1])

        # Truncate and return
        return (summary[:100] + "...") if len(summary) > 100 else summary


    @staticmethod
    # Get caller function name using the optimized method
    def get_function_name(depth=1):
        """Get the name of the calling function with optimal performance."""
        try:
            return sys._getframe(depth).f_code.co_name
        except (AttributeError, ValueError, ImportError):
            try:
                import inspect
                frame = inspect.currentframe()
                if frame is not None:
                    for _ in range(depth):
                        frame = frame.f_back
                        if frame is None:
                            return "unknown_depth"
                    return frame.f_code.co_name
                return "no_frame"
            except Exception:
                return "unknown"
            finally:
                if 'frame' in locals():
                    del frame



