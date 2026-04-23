import logging
from vertexai.generative_models import GenerativeModel
from langchain_google_vertexai import ChatVertexAI
from langchain_google_vertexai import HarmBlockThreshold, HarmCategory
from com.homedepot.magic_apron_assistant.logging.LLMCallLogger import LLMCallLogger
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    MODEL_NAME_FLASH_025,
    MODEL_NAME_FLASH,
    MODEL_NAME_FLASH_002,
    MODEL_NAME_PRO_002,
    MAX_OUTPUT_TOKENS_FLASH,
    THINKING_BUDGET,
)
logger = logging.getLogger(__name__)




class VertexAIGenAIModelLoader:

    @staticmethod
    def get_google_vertexai_models(model_name, temperature, max_tokens, top_p):
        try:
            project = ConfigurationManagerUtils.project_name
            location = ConfigurationManagerUtils.region

            MODEL_NAME = MODEL_NAME_FLASH_025
            if model_name == "flash001":
                MODEL_NAME = MODEL_NAME_FLASH
            if model_name == "flash002":
                MODEL_NAME = MODEL_NAME_FLASH_002
            if model_name == "flash25":
                MODEL_NAME = MODEL_NAME_FLASH_025
            if model_name == "pro002":
                MODEL_NAME = MODEL_NAME_PRO_002

            logger.info(f"Vertex loader: model_name={model_name} -> {MODEL_NAME}")

            _, safety_settings = VertexAIGenAIModelLoader.get_config_safety_settings(temperature, max_tokens, top_p)


            llm = ChatVertexAI(
                model_name=MODEL_NAME,
                max_output_tokens=MAX_OUTPUT_TOKENS_FLASH if model_name.startswith("flash") else max_tokens,
                temperature=temperature,
                top_p=top_p,
                safety_settings=safety_settings,
                project=project,
                location=location,
                api_transport='grpc',
                thinking_budget=THINKING_BUDGET,
                model_kwargs={"include_thoughts": False}
            )

            # Create and attach the request-scoped callback
            callback = LLMCallLogger(model_name=model_name)
            # Set callbacks on the model
            if not hasattr(llm, "callbacks") or llm.callbacks is None:
                llm.callbacks = [callback]
            else:
                # Add callback only if no similar one exists
                if not any(isinstance(cb, LLMCallLogger) for cb in llm.callbacks):
                    llm.callbacks.append(callback)

            return llm
        except Exception:
            logger.exception('Exception in get_google_vertexai_models in VertexAIGenAIModelLoader')
            return None

    @staticmethod
    def get_config_safety_settings(temperature, max_tokens, top_p):
        try:
            generation_config = {
                "max_output_tokens": max_tokens,
                "temperature": temperature,
                "top_p": top_p,
                "thinking_budget": THINKING_BUDGET,
                # check if we need this
                "include_thoughts": False
            }

            safety_settings = {
                HarmCategory.HARM_CATEGORY_UNSPECIFIED: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
                HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE,
                HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
            }
            return generation_config, safety_settings

        except Exception:
            logger.exception('Exception in get_config_safety_settings in VertexAIGenAIModelLoader')
            return None, None
