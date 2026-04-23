import os
import json
import logging
from ast import literal_eval
from collections import OrderedDict
from langchain_core.tracers.langchain import wait_for_all_tracers

from com.homedepot.magic_apron_assistant.constants import ConfigOptions
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainUtils import LangChainUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptLoader import PromptLoader
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptUtils import PromptUtils
from com.homedepot.magic_apron_assistant.processors.SearchProcessor import SearchProcessor
from com.homedepot.magic_apron_assistant.utils.genai_utils.ModelLoaderUtils import ModelLoaderUtils
from com.homedepot.magic_apron_assistant.generate_questions.GenerateQuestions import GenerateQuestions
from com.homedepot.magic_apron_assistant.validators.MagicApronAssistantInput import MagicApronAssistantInput
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    TEMPERATURE,
    REDUCED_TEMPERATURE,
    MAX_OUTPUT_TOKENS,
    TOP_P,
)
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.constants.Constants import ANSWER_SUMMARIZATION_LENGTH


logger = logging.getLogger(__name__)

class QuestionReformulationService:
    # Retrieve the query parameter
    def __init__(self):
        pass

    @staticmethod
    @TracingUtils.traced_process("app.question_reformulation_request")
    async def question_reformulation_request(model_name, user_question, chat_history, product_taxonomy, product_label, description, service_name):
        llm_response_data = ""
        try:
            #TODO remove after all stages are released
            # model_name_override = await RehubConfigOrchestrator.get_value_from_config_service(ConfigOptions.OVERRIDE_MODEL_NAME, model_name)
            model_name_override = RequestContext.get_effective_model_name()
            if RequestContext.get_model_override_name():
                logger.info(f"{LangChainUtils.get_function_name(1)}|{RequestContext.get_request_id()}|Overriding model name from {model_name} to {model_name_override}")
            model = ModelLoaderUtils.load_model(model_name_override, TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)

            prompt_input = {
                "Question": user_question,
                "chat_history": chat_history,
                "product_taxonomy": product_taxonomy,
                "product_label": product_label,
                "description": description
            }

            prompt_template = await PromptLoader.get_prompt("QUESTION_REFORMULATION", model_name)

            llm_response_data = await PromptUtils.process_prompt_with_model(
                model=model,
                prompt_input=prompt_input,
                prompt_template= prompt_template.get(service_name)
            )
            return llm_response_data
        except MagicApronException:
            raise
        except Exception as e:
            err_msg = f"Error in construct_final_response in QuestionReformulationService: %s"
            logger.exception(err_msg, e,exc_info=True)
            raise
        finally:
            wait_for_all_tracers()

    @staticmethod
    @TracingUtils.traced_process("app.question_reformulation_service.summarize_single_answer")
    async def summarize_single_answer(answer, model_name):
        llm_response_data = ""
        try:
            # TODO remove after all stages are released
            # model_name_override = await RehubConfigOrchestrator.get_value_from_config_service(ConfigOptions.OVERRIDE_MODEL_NAME, model_name)
            model_name_override = RequestContext.get_effective_model_name()
            if RequestContext.get_model_override_name():
                logger.info(f"{LangChainUtils.get_function_name(1)}|{RequestContext.get_request_id()}|Overriding model name from {model_name} to {model_name_override}")
            model = ModelLoaderUtils.load_model(model_name_override, TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)

            prompt_input = {
                "current_response": answer,
                "ANSWER_SUMMARIZATION_LENGTH": ANSWER_SUMMARIZATION_LENGTH
            }

            model_name = model_name_override or Constants.MODEL_NAME_FLASH_002
            llm_response_data = await PromptUtils.process_prompt_with_model(
                model=model,
                prompt_input=prompt_input,
                prompt_template= await PromptLoader.get_prompt("ANSWER_SUMMARIZATION", model_name)
            )
            return llm_response_data

        except Exception as e:
            logger.exception("Error in summarize_single_answer in QuestionReformulationService: %s", str(e), exc_info=True)
        finally:
            wait_for_all_tracers()
            return llm_response_data
