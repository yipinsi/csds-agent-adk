import asyncio
import vertexai
import json
import inspect
from typing import AsyncIterable, Union, Annotated
from vertexai.generative_models import GenerativeModel, grounding, Tool, GenerationConfig, FunctionDeclaration, ToolConfig, Part, Content

import logging
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainUtils import LangChainUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptLoader import PromptLoader
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptUtils import PromptUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch, ConfigOptions
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks
from com.homedepot.magic_apron_assistant.external_services.rest.nonproduct.NonProductRetrieverService import \
    NonProductRetrieverService
from pydantic import BaseModel, Field
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_vertexai import ChatVertexAI
from google.cloud.aiplatform_v1beta1.types import Tool as VertexTool # tools for Gemini 2.0
from google.genai import errors as genai_errors

logger = logging.getLogger(__name__)

from com.homedepot.magic_apron_assistant.agents.common.configs import (
    TEMPERATURE,
    MAX_OUTPUT_TOKENS,
    TOP_P,
    ZERO_TEMPERATURE
)
from com.homedepot.magic_apron_assistant.utils.genai_utils.ModelLoaderUtils import ModelLoaderUtils
from langchain.agents import create_openai_tools_agent, AgentExecutor, create_tool_calling_agent
from langchain_core.prompts import ChatPromptTemplate
from google.cloud.aiplatform_v1beta1.types import Tool as VertexTool
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
logger = logging.getLogger(__name__)


class GenericDetailsProcessor:
    @staticmethod
    @TracingUtils.traced_process("app.generic_details_processor.get_generic_details")
    async def get_generic_details(model, model_name, prompt_input):
        response = await PromptUtils.process_prompt_with_model(model=model,
                                                               prompt_input=prompt_input,
                                                               prompt_template=await PromptLoader.get_prompt("GENERIC_ANSWER_PROMPT", model_name)
                                                               )
        response = response.replace("json", "").replace("```", "")
        return response

    @staticmethod
    @TracingUtils.traced_process("app.generic_details_processor.get_project_guide_details")
    async def get_project_guide_details(model_name, reform_question):
        """
        Generates project guide details for the Home/PLP page using Google search grounding.

        Args:
            model_name (str): The name of the model to use (e.g., "flash002").
            reform_question (str): The user question in reformulated form.
        Returns:
            str: Response from the AI model.
        """
        # TODO remove after all stages are released
        # model_name = await RehubConfigOrchestrator.get_value_from_config_service(ConfigOptions.OVERRIDE_MODEL_NAME, model_name)
        model_name_override = RequestContext.get_effective_model_name()
        if RequestContext.get_model_override_name():
            logger.info(f"{LangChainUtils.get_function_name(1)}|{RequestContext.get_request_id()}|Overriding model name from {model_name} to {model_name_override}")
        model_name = model_name_override
        try:
            # Default to pro-1.5 model if model_name is not specified
            model = ModelLoaderUtils.load_model(model_name, ZERO_TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)
        except Exception as e:
            logger.error(f"Error generating project guide - Failed to load vertex ai model: {str(e)}", exc_info=True)
            raise Exception("An error occurred while processing your request.") from e

        try:
            if model_name.startswith("flash"):
                # Gemini 2.0 google search grounding
                google_search_tool = VertexTool(google_search={})
            else:
                # Gemini 1.5 google search grounding
                google_search_tool = Tool.from_google_search_retrieval(grounding.GoogleSearchRetrieval())

            # Standardize the style - same as promptutils
            prompt_template = await PromptLoader.get_prompt("PROJECT_GUIDE_PROMPT", model_name)
            prompt = ChatPromptTemplate.from_template(prompt_template)
            base_chain = prompt | model
            prompt_input = {'Question': reform_question}

            chain = LangChainUtils.ensure_model_has_callback_and_config(
                base_chain,
                run_name="gen_product_guide_details",
                caller_info=LangChainUtils.get_function_name(1)
            )
            response_or_iterator = await GenericDetailsProcessor.safe_project_guide_invoke(chain, prompt_input, tools=[google_search_tool])

        except genai_errors.APIError as e:
            logger.error(f"Error generating project guide - Google GenAI API error: code: {str(e.code)}, message: {str(e.message)}", exc_info=True)
            raise Exception("An error occurred while processing your request.") from e
        except Exception as e:
            logger.error(f"Error generating project guide: {str(e)}")
            raise Exception("An error occurred while processing your request.") from e

        # If it's an async iterable (i.e., stream=True was used or forced)
        if isinstance(response_or_iterator, AsyncIterable):
            response_text = ""
            async for chunk in response_or_iterator:
                response_text += getattr(chunk, "content", "")  # or inspect the chunk shape
            return response_text
        else:
            # Otherwise, await it normally (non-streaming)
            response = response_or_iterator
            return getattr(response, "content", None)

    async def get_product_pdf_details(
        oms_id: Annotated[str, Field(description="The OMS ID of the product")],
        Question: Annotated[str, Field(description="A user-provided question about the product")]
    ):
        """
        Tool to retrieves detailed product PDF information.

        Examples:
        QUESTION: "Does it come with an icemaker?"

        Args:
            oms_id (str): The OMS ID of the product.
            Question (str): A user-provided Question about the product.

        Returns:
            str: Formatted text chunks containing product document details.
        """
        try:
            # Normalize inputs to string format for Gemini compatibility
            oms_id = str(oms_id)

            # Log the request
            logger.info(f"Fetching product PDF details for OMS_ID: {oms_id}, Question: {Question}")

            # create async tasks
            tasks = {}
            if await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.NON_PRODUCT_VECTORSTORE_PDF_ENABLED):
                tasks["pdf_vector_store_api_task"] = AsyncUtilsTasks.run_async_task(
                    NonProductRetrieverService.retrieve_non_products(query=Question, omsids=[oms_id], doc_type="pdf"),
                )

            # Run async tasks to retrieve product details
            task_results = await AsyncUtilsTasks.run_async_tasks(list(tasks.values()))
            results = {key: value for key, value in zip(tasks.keys(), task_results)}

            pdf_vector_store_api_result= results.get('pdf_vector_store_api_task')

            # Format pdf vector store result
            pdf_content_context_chunks = ""
            if pdf_vector_store_api_result:
                pdf_parent_chunks = pdf_vector_store_api_result.get("parent_chunks", {})
                if pdf_parent_chunks:
                    for chunk_id, chunk_value in pdf_parent_chunks.items():
                        if isinstance(chunk_value, dict):
                            pdf_content = chunk_value.get("context", "")
                            pdf_content_context_chunks += pdf_content

            return pdf_content_context_chunks

        except Exception as e:
            logger.error(f"Error fetching product PDF details: {str(e)}", exc_info=True)
            return ""

    @staticmethod
    async def get_PIP_product_guide_details(model_name, guide_input):
        """
        Generates project guide details for the Home/PLP page using Google search grounding.

        Args:
            model_name (str): The name of the model to use (e.g., "flash002").
            guide_input (dict): The user question for project guide intent and the product oms_id.
        Returns:
            str: Response from the AI model.
        """

        # Fetch product PDF details
        pdf_results = await GenericDetailsProcessor.get_product_pdf_details(
            oms_id=guide_input["oms_id"],
            Question=guide_input["user_question"]
        )

        try:
            # Default to pro-1.5 model if model_name is not specified
            model = ModelLoaderUtils.load_model(model_name, ZERO_TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)
        except Exception as e:
            logger.error(f"Error generating PIP project guide - Failed to load vertex ai model: {str(e)}",
                         exc_info=True)
            raise Exception("An error occurred while processing your request.") from e

        try:
            prompt_template = await PromptLoader.get_prompt("PIP_PRODUCT_GUIDE_PROMPT", model_name)
            prompt_with_pdf = ChatPromptTemplate.from_template(prompt_template)
            base_chain = prompt_with_pdf | model

            if pdf_results:
                logger.info(f"Generating PIP product guide for OMS_ID: {guide_input['oms_id']}, Question: {guide_input['reform_question']} using product PDF knowledge")

                prompt_input = {'Question': guide_input["reform_question"], 'product_pdf_chunks': pdf_results}
                chain = LangChainUtils.ensure_model_has_callback_and_config(
                    base_chain,
                    run_name="pip_pdf_product_guide_details",
                    caller_info=LangChainUtils.get_function_name(1)
                )
                response_or_iterator = await GenericDetailsProcessor.safe_project_guide_invoke(chain, prompt_input)
            else:
                logger.info(f"Generating PIP product guide for OMS_ID: {guide_input['oms_id']}, Question: {guide_input['reform_question']} using Google search grounding")
                # If no PDF results, use google search grounding instead
                if model_name.startswith("flash"):
                    # Gemini 2.0 google search grounding
                    google_search_tool = VertexTool(google_search={})
                else:
                    # Gemini 1.5 google search grounding
                    google_search_tool = Tool.from_google_search_retrieval(grounding.GoogleSearchRetrieval())

                prompt_input = {'Question': guide_input["reform_question"], 'product_pdf_chunks': ""}
                chain = LangChainUtils.ensure_model_has_callback_and_config(
                    base_chain,
                    run_name="pip_tool_product_guide_details",
                    caller_info=LangChainUtils.get_function_name(1)
                )
                response_or_iterator = await GenericDetailsProcessor.safe_project_guide_invoke(chain, prompt_input,
                                                                                               tools=[google_search_tool])

        except genai_errors.APIError as e:
            logger.error(f"Error generating PIP project guide - Google GenAI API error: code: {str(e.code)}, message: {str(e.message)}", exc_info=True)
            raise Exception("An error occurred while processing your request.") from e
        except Exception as e:
            logger.error(f"Error generating PIP project guide: {str(e)}")
            raise Exception("An error occurred while processing your request.") from e

        # If it's an async iterable (i.e., stream=True was used or forced)
        if isinstance(response_or_iterator, AsyncIterable):
            response_text = ""
            async for chunk in response_or_iterator:
                response_text += getattr(chunk, "content", "")  # or inspect the chunk shape
            return response_text
        else:
            # Otherwise, await it normally (non-streaming)
            response = response_or_iterator
            return getattr(response, "content", None)

    @staticmethod
    async def safe_project_guide_invoke(chain, prompt_input, **kwargs):
        """
        Safely invoke a LangChain chain, using async if supported, or falling back to sync execution.

        Args:
            chain (object): The chain to invoke (e.g., prompt | model).
            prompt_input (dict): The input to feed into the chain.
            **kwargs: Additional arguments to pass to the chain's invoke.

        Returns:
            The response from the model.
        """
        try:
            result = chain.ainvoke(prompt_input, **kwargs)

            if inspect.isawaitable(result):
                return await result
            else:
                logger.warning("Non-awaitable returned from ainvoke. Falling back to sync.")
                return await asyncio.to_thread(chain.invoke, prompt_input, **kwargs)

        except TypeError as e:
            if "can't be used in 'await'" in str(e):
                logger.warning("TypeError in ainvoke. Falling back to sync.")
                logger.warning("Consider using gRPC transport for better async support.")
                return await asyncio.to_thread(chain.invoke, prompt_input, **kwargs)
            else:
                raise
