import asyncio
import inspect
import logging
import time
from typing import Any, Dict, Type, T

from langchain_core.prompts import ChatPromptTemplate
from langchain_google_vertexai import ChatVertexAI

from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainUtils import LangChainUtils
from com.homedepot.magic_apron_assistant.utils.audit_utils.AuditMetricsCaptureUtils import AuditMetricsCaptureUtils

logger = logging.getLogger(__name__)

class PromptUtils:

    @staticmethod
    async def process_prompt_with_model(model, prompt_input, prompt_template):
        """
        Combines the steps of creating a prompt, building a processing chain, and invoking it.

        Args:
            model (object): The language model to use for inference.
            prompt_input (dict): The input data to feed into the prompt chain.
            prompt_template (str): The template to structure the prompt.

        Returns:
            str: The processed response from the language model or an error message.
        """
        try:
            # Step 1: Create the prompt from the template
            prompt = ChatPromptTemplate.from_template(prompt_template)

            # Step 2: Create the chain by combining the prompt and model
            base_chain = prompt | model

            # Configure the model with a single callback
            caller_fn = LangChainUtils.get_function_name(3)
            chain = LangChainUtils.ensure_model_has_callback_and_config(
                base_chain,
                run_name="promptutils_to_model_chain",
                caller_info=caller_fn
            )

            # Step 3: Invoke the chain and record latency
            start_time = time.time()
            response = await PromptUtils.safe_model_invoke(chain, prompt_input)
            ## check if the model without thinking is used
            logger.info(f"PromptUtils response: {response}")

            latency_ms = (time.time() - start_time) * 1000
            logger.info(
                f"Time taken for model inference PromptUtils: {latency_ms:.2f} ms | "
                f"fn={caller_fn}"
            )
            # Unified capture
            AuditMetricsCaptureUtils.capture_prompt_inference_metrics(
                model=model,
                response=response,
                latency_ms=latency_ms,
                default_module_name="prompt_utils_invoke",
                caller_function=caller_fn,
                prompt_version="v1"
            )


            # Step 4: Extract content if available
            return getattr(response, 'content', response)
        except MagicApronException:
            raise
        except Exception as e:
            logger.exception("Error processing prompt: %s", e, exc_info=True)
            raise

    @staticmethod
    async def process_prompt_with_structured_output(
            model: ChatVertexAI,
            prompt_input: Dict[str, Any],
            prompt_template: str,
            output_schema: Type[T]
    ) -> T:
        """
        Process a prompt template with a model configured for structured output.

        Args:
            model: The language model to use for inference.
            prompt_input: The input data to feed into the prompt chain.
            prompt_template: The template to structure the prompt.
            output_schema: The Pydantic model class defining the output structure.

        Returns:
            An instance of the output_schema with the structured response.

        Raises:
            MagicApronException: If a known exception occurs.
            Exception: For unexpected errors during processing.
        """
        try:
            # Create the prompt from the template
            prompt = ChatPromptTemplate.from_template(prompt_template)

            # Configure model for structured output - this returns a new chain!
            structured_model = model.with_structured_output(output_schema, include_raw=True)

            # Create the complete chain
            base_chain = prompt | structured_model

            # Configure the chain with callbacks
            caller_fn = LangChainUtils.get_function_name(3)
            chain = LangChainUtils.ensure_model_has_callback_and_config(
                base_chain,
                run_name="promptutils_structured_chain",
                caller_info=caller_fn
            )

            # Invoke the chain and record latency
            start_time = time.time()
            response = await PromptUtils.safe_model_invoke(chain, prompt_input)
            latency_ms = (time.time() - start_time) * 1000
            raw_response = response["raw"] if isinstance(response, dict) else {}
            structured_response = response["parsed"] if isinstance(response, dict) else {}

            logger.info(
                f"Time taken for structured model inference: {latency_ms:.2f} ms | "
                f"Output type: {type(response).__name__}"
            )
            AuditMetricsCaptureUtils.capture_prompt_inference_metrics(
                model=model,
                response=raw_response,
                latency_ms=latency_ms,
                default_module_name="prompt_utils_structured_invoke",
                caller_function=caller_fn,
                prompt_version="v1"
            )


            # Validate response is of expected type
            if not isinstance(structured_response, output_schema):
                logger.error(
                    f"Unexpected response type. Expected {output_schema.__name__}, "
                    f"got {type(structured_response).__name__}"
                )
                raise ValueError(f"Invalid response type: {type(structured_response)}")

            return structured_response

        except MagicApronException:
            raise
        except Exception as e:
            logger.exception(f"Error processing structured prompt: {e}")
            raise

    @staticmethod
    async def safe_model_invoke(chain: Any, prompt_input):
        """
        Safely invoke a LangChain chain, using async if supported, or falling back to sync execution.

        Args:
            chain (object): The chain to invoke (e.g., prompt | model).
            prompt_input (dict): The input to feed into the chain.

        Returns:
            The response from the model.
        """
        try:
            result = chain.ainvoke(prompt_input)

            if inspect.isawaitable(result):
                return await result
            else:
                logger.warning("Non-awaitable returned from ainvoke. Falling back to sync.")
                return await asyncio.to_thread(chain.invoke, prompt_input)

        except TypeError as e:
            if "can't be used in 'await'" in str(e):
                logger.warning("TypeError in ainvoke. Falling back to sync.")
                logger.warning("Consider using gRPC transport for better async support.")
                return await asyncio.to_thread(chain.invoke, prompt_input)
            else:
                raise