import json
import logging
import sys
from typing import Any, Type, Optional
import requests
from langchain.agents import AgentExecutor
from com.homedepot.magic_apron_assistant.logging.LLMCallLogger import LLMCallLogger
# from langchain.memory import ConversationBufferMemory
from com.homedepot.magic_apron_assistant.utils.common_utils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import PRODUCT_DETAILS_SPECS_QUERY
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator

logger = logging.getLogger(__name__)
headers = {"x-experience-name": "graphqlApi"}
url = "https://www.edge-pr.homedepot.com/federation-gateway/graphql"


class LangChainUtils:

    # @staticmethod
    # def prepare_chat_memory(user_convo):
    #     """
    #     Prepares the chat memory object for Gemini based on user conversation.
    #
    #     Args:
    #     user_convo (list): A list of dictionaries representing the user conversation.
    #
    #     Returns:
    #     ConversationBufferMemory: The chat memory object containing the conversation history.
    #     """
    #     try:
    #         # Create a memory object to track the conversation history
    #         memory = ConversationBufferMemory(
    #             # Key to identify the memory
    #             memory_key="chat_history",
    #             # Key to identify user messages
    #             input_key="user_question"
    #         )
    #
    #         # Iterate through each message in the user conversation
    #         for i in user_convo:
    #             # If the message type is 'user', add the user message to the chat memory
    #             if i['type'] == 'user':
    #                 memory.chat_memory.add_user_message(i['content'])
    #                 # If the message type is 'bot', add the bot message to the chat memory
    #             if i['type'] == 'bot':
    #                 memory.chat_memory.add_ai_message(i['content'])
    #
    #         # Return the chat memory object
    #         return memory
    #     except Exception:
    #         logger.exception("Error in prepare_chat_memory in GoogleVertexAIChatBot ", exc_info=True)
    #         return None

    @staticmethod
    async def suggested_product_details(item_id: str, store_id: str, zip_code: str):
        """Gets details about a product, including features about things it comes with or general attributes.

        This includes anything such as product features, technical specifications, or general inquiries about the product.

        Examples:
        * QUESTION: "Does it come with an icemaker?"
        ANSWER: "Yes, it features an icemaker."

        Args:
        item_id (str): The OMS ID of the product.
        store_id (str): The store ID associated with the product.
        zip_code (str): The ZIP code associated with the store.

        Returns:
        dict: A dictionary containing the product details.
        """
        if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.PRODUCT_CLIENT_ONLY_PRODUCT_QUERY_ENABLED) is False:
            logger.warning("Product details specs query is disabled.")
            return {}

        product_specification_vars = {
            "itemId": item_id,
            "storeId": store_id,
            "zipCode": zip_code,
        }

        # make the http GET request to Countdown API

        api_result = await AsyncHttpClient.fetch_data(
            url=url,
            payload={
                "query": PRODUCT_DETAILS_SPECS_QUERY,
                "variables": product_specification_vars
            },
            headers=headers
        )

        try:
            response = json.dumps(api_result.json())
        except Exception as e:
            response = e
        return response


    @staticmethod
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


    @staticmethod
    def ensure_model_has_callback(model, log_parent_only=True):
        # Get the callback from the model, or create a new one if needed

        model_callback = None
        for cb in getattr(model, "callbacks", []) or []:
            if isinstance(cb, LLMCallLogger):
                model_callback = cb
                break

        # Get existing callbacks
        existing_callbacks = getattr(model, "callbacks", []) or []

        if not model_callback:
            model_callback = LLMCallLogger(model_name=getattr(model, 'model_name', 'unknown'), log_parent_only=log_parent_only)
            # Attach to the list if it doesn't already have one
            existing_callbacks.append(model_callback)

        return model_callback, existing_callbacks


    @staticmethod
    def ensure_model_has_callback_and_config(model, run_name=None, caller_info=None, log_parent_only=True, source="direct_chain"):
        """
        Ensures the model has our custom callback attached and proper configuration set.

        Args:
            log_parent_only:
            run_name: Optional name for the run to include in config
            caller_info: Optional caller information for metadata

        Returns:
            Configured model with callback attached
        """
        try:
            # Get both the callback and all callbacks
            callback, all_callbacks = LangChainUtils.ensure_model_has_callback(model, log_parent_only=log_parent_only,)

            # Prepare config
            config = {
                "run_name": run_name or "default_run",
                "metadata": {"caller_info": caller_info or LangChainUtils.get_function_name(2), "model_name": LangChainUtils.extract_model_name(model)},
                "callbacks": all_callbacks,
                "source": source,
                "model_name": LangChainUtils.extract_model_name(model)
            }

            # Return configured model with all callbacks
            return model.with_config(config)
        except (AttributeError, TypeError) as e:
            logger.warning(f"Could not fully configure model: {e}")
            return model


    @staticmethod
    def configure_agent_executor(model, agent, tools, callback_logger=None, intermediate_steps=False, run_name=None, caller_info=None, verbose=False):
        """
        Configures an AgentExecutor with proper callbacks and configuration

        Args:
            agent: The agent to execute
            tools: The tools available to the agent
            callback_logger: The callback to use (if None, no callbacks will be used)
            intermediate_steps: Whether to return intermediate steps
            run_name: Optional name for the run
            caller_info: Optional caller information for metadata
            verbose: Whether to enable verbose output

        Returns:
            Configured AgentExecutor
        """
        try:
            # Get callbacks from the model if provided
            callbacks_list = [callback_logger] if callback_logger else []

            # Create the agent executor with callbacks and config
            return AgentExecutor(
                agent=agent,
                tools=tools,
                verbose=verbose,
                callbacks=callbacks_list,
                return_intermediate_steps=intermediate_steps

            ).with_config({
                "run_name": run_name or "agent_executor",
                "metadata": {
                    "caller_info": caller_info or LangChainUtils.get_function_name(1),
                    "source": "agent_executor",
                    "model_name": LangChainUtils.extract_model_name(model)
                }
            })
        except Exception as e:
            logger.warning(f"Error configuring agent executor: {e}")
            return AgentExecutor(agent=agent, tools=tools, verbose=verbose)



    @staticmethod
    def get_callback_from_model(model: Any ) -> Optional[Any]:
        """
        Extract a specific callback instance from a model's config or callbacks attribute.

        Args:
            model: The LangChain model or Runnable object.

        Returns:
            The matching callback instance if found, else None.
        """
        # Check callbacks inside config
        for cb in getattr(model, "config", {}).get("callbacks", []):
            if isinstance(cb, LLMCallLogger):
                return cb

        # Check top-level .callbacks if available (VertexAIChat models)
        for cb in getattr(model, "callbacks", []) or []:
            if isinstance(cb, LLMCallLogger):
                return cb

        return None

    @staticmethod
    def extract_model_name(runnable_sequence):
        """
        Extract model name from a RunnableSequence.

        Args:
            runnable_sequence: A LangChain RunnableSequence object

        Returns:
            str: The model name if found, otherwise None
        """
        # Check if it's a direct model (no steps)
        if hasattr(runnable_sequence, 'model_name'):
            return runnable_sequence.model_name

        # Check if it has steps with a 'last' attribute (typical RunnableSequence structure)
        if hasattr(runnable_sequence, 'last'):
            if hasattr(runnable_sequence.last, 'model_name'):
                return runnable_sequence.last.model_name

        # Check if it has a middle and last structure
        if hasattr(runnable_sequence, 'middle') and hasattr(runnable_sequence, 'last'):
            if hasattr(runnable_sequence.last, 'model_name'):
                return runnable_sequence.last.model_name

        # If we have an object with steps attribute (some RunnableSequences)
        if hasattr(runnable_sequence, 'steps'):
            # Try to find a ChatVertexAI or similar object in steps
            for step in runnable_sequence.steps:
                if hasattr(step, 'model_name'):
                    return step.model_name

                # For nested sequences
                if hasattr(step, 'last') and hasattr(step.last, 'model_name'):
                    return step.last.model_name

        return "unknown_model"