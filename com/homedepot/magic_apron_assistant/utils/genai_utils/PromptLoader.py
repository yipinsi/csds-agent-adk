import importlib
import pkgutil
import inspect

import asyncio
from langchain_core.prompts import ChatPromptTemplate
from pandas.core.computation.ops import Constant

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks


class PromptLoader:
    PROMPT_REGISTRY = {}

    @classmethod
    def _resolve_model_family(cls, model, default="pro002") -> str:
        # If model name

        effective_model_name = ""
        if "flash" in model:
            effective_model_name = "flash"
        elif "pro" in model:
            effective_model_name = "pro"
        else:
            effective_model_name = None

        return effective_model_name

    @staticmethod
    def initialize(root_pkg: str = "com.homedepot.magic_apron_assistant.generative_ai.prompt"):

        root_module = importlib.import_module(root_pkg)
        for finder, model_family, is_pkg in pkgutil.iter_modules(root_module.__path__):
            if not is_pkg:
                continue

            PromptLoader.PROMPT_REGISTRY[model_family] = {}
            model_pkg= f"{root_pkg}.{model_family}"
            model_module = importlib.import_module(model_pkg)

            for _, file_name, is_file_pkg in pkgutil.iter_modules(model_module.__path__):
                if is_file_pkg:
                    continue    # skip nested packages

                file_pkg = f"{model_pkg}.{file_name}"
                try:
                    file_module = importlib.import_module(file_pkg)
                except Exception as e:
                    print(f"[WARN] Skipping {file_pkg}: {e}")
                    continue

                for name, obj in inspect.getmembers(file_module):
                    if not name.startswith("__") and isinstance(obj, (str, dict)):
                        PromptLoader.PROMPT_REGISTRY[model_family][name] = obj


        # for model_family, prompts in PromptLoader.PROMPT_REGISTRY.items():
        #     for prompt_name in prompts:
        #         print(f"{model_family}.{prompt_name}")

    @staticmethod
    async def get_prompt(prompt_type: str, model_name=None):
        """
        Dynamically load model specific prompt.
        """

        # Flash or default(pro) prompts are available now
        model_family = PromptLoader._resolve_model_family(model_name)
        if model_family is None:
            model_name = await RehubConfigOrchestrator.get_value_from_config_service(Constants.DEFAULT_MODEL_NAME)
            model_family = PromptLoader._resolve_model_family(model_name)
        try:
            prompt = PromptLoader.PROMPT_REGISTRY[model_family][prompt_type]
            return prompt
        except KeyError:
            raise ValueError(f"Prompt '{prompt_type}' not found for model '{model_name}'")

    @staticmethod
    def get_prompt_for_model(prompt_type: str, model):
        """
        Dynamically load model specific prompt.
        """
        # Flash or default(pro) prompts are available now
        model_family = PromptLoader._resolve_model_family(model)
        try:
            prompt = PromptLoader.PROMPT_REGISTRY[model_family][prompt_type]
            return prompt
        except KeyError:
            raise ValueError(f"Prompt '{prompt_type}' not found for model '{model_family}'")

    @staticmethod
    async def custom_bestmatch_prompt(oms_id, store_id, store_zip, product_taxonomy, description, product_label, model_name):
        system_prompt = await PromptLoader.get_prompt("CHATBOT_INSTRUCTION", model_name) + f"""
           - If the question has store id extract and replace store_id value.
           - If the question has store zip extract and replace delivery_zip value.
           - If you can`t answer the user question with the information above, select a tool that might have that information and use it.

           ### Given extracted product information, agent_tools, and general home improvement information, answer the following question:
           ### Current product information:
           * PRODUCT ID: {oms_id}
           * STORE ID: {store_id}
           * ZIP CODE: {store_zip}
           * PRODUCT NAME: {product_label}
           * TAXONOMY: {product_taxonomy}
           * PRODUCT DESCRIPTION: {description}

           """ + await PromptLoader.get_prompt("RECS_EXAMPLE", model_name) + await PromptLoader.get_prompt("RECS_TOOLS_DEFINATION", model_name)

        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", system_prompt),
                ("human", "{input}"),
                ("placeholder", "{agent_scratchpad}"), ])

        return prompt

    @staticmethod
    async def custom_qna_prompt(oms_id, store_id, store_zip, product_taxonomy, description, product_label, model_name):
        system_prompt = (await PromptLoader.get_prompt("CUSTOM_CHATBOT_PREFIX", model_name) + "\n" + await PromptLoader.get_prompt("QNA_TOOLS_DEFINITION",
                                                                                             model_name) +
                         await PromptLoader.get_prompt("QNA_EXAMPLE", model_name) + await PromptLoader.get_prompt("CUSTOM_QNA_PROMPT", model_name)
                         + f"""### Given extracted product information, agent_tools, and general home improvement information, answer the following user_question:
            ### Current product information:
            * PRODUCT ID: {oms_id}
            * STORE ID: {store_id}
            * ZIP CODE: {store_zip}
            * TAXONOMY: {product_taxonomy}
            * PRODUCT DESCRIPTION: {description}
            * PRODUCT NAME: {product_label}""")


        prompt = ChatPromptTemplate.from_messages(
            # chat_history +
            [
                ("system", system_prompt),
                ("human", "{input}"),
                ("placeholder", "{agent_scratchpad}"),
            ])

        return prompt