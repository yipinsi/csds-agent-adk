import os
import logging
from langchain_openai import AzureChatOpenAI
from com.homedepot.magic_apron_assistant.constants import Constants

logger = logging.getLogger(__name__)

class AzureModelLoader:
    @staticmethod
    def chat_gpt_llm_gpt_4o(temperature=0.3, max_tokens=500, top_p=0.95):
        os.environ["OPENAI_API_TYPE"] = "azure"
        os.environ["AZURE_OPENAI_ENDPOINT"] = Constants.AZURE_OPENAI_ENDPOINT
        os.environ["OPENAI_API_VERSION"] = Constants.AZURE_OPENAI_API_VERSION

        # Fetch API key from environment variable (constant removed for security)
        api_key = os.getenv("AZURE_OPENAI_API_KEY")
        if not api_key:
            raise ValueError("AZURE_OPENAI_API_KEY environment variable is not set")

        model_name_lower = "gpt-4o"
        deployment_name = "gpt-4o"
        max_tokens = Constants.GPT_MAX_TOKENS
        temperature = Constants.GPT_TEMPERATURE

        return AzureChatOpenAI(
            deployment_name=deployment_name,
            model_name=model_name_lower,
            temperature=temperature,
            max_tokens=max_tokens,
            # top_p=TOP_P,
            azure_endpoint=Constants.AZURE_OPENAI_ENDPOINT,
            azure_deployment=deployment_name,
            api_key=api_key,
            api_version=Constants.AZURE_OPENAI_API_VERSION
        )

    @staticmethod
    def chat_gpt_demo_llm_gpt_4o(temperature=0.3, max_tokens=500, top_p=0.95):
        os.environ["OPENAI_API_TYPE"] = "azure"
        os.environ["AZURE_OPENAI_ENDPOINT"] = Constants.DEMO_AZURE_OPENAI_ENDPOINT
        os.environ["OPENAI_API_VERSION"] = Constants.DEMO_AZURE_OPENAI_API_VERSION

        # Fetch demo API key from environment variable (constant removed for security)
        api_key = os.getenv("DEMO_AZURE_OPENAI_API_KEY")
        if not api_key:
            raise ValueError("DEMO_AZURE_OPENAI_API_KEY environment variable is not set")

        model_name_lower = "gpt-4o-08-06-ptu-prod"
        deployment_name = "gpt-4o-08-06-ptu-prod"


        max_tokens = Constants.GPT_MAX_TOKENS
        temperature =Constants.TEMPERATURE
        return AzureChatOpenAI(
            deployment_name=deployment_name,
            model_name=model_name_lower,
            temperature=temperature,
            max_tokens=max_tokens,
            # top_p=TOP_P,
            azure_endpoint=Constants.DEMO_AZURE_OPENAI_ENDPOINT,
            azure_deployment=deployment_name,
            api_key=api_key,
            api_version=Constants.DEMO_AZURE_OPENAI_API_VERSION
        )

