import logging

from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.utils.genai_utils.AzureModelLoader import AzureModelLoader
from com.homedepot.magic_apron_assistant.utils.genai_utils.VertexAIGenAIModelLoader import VertexAIGenAIModelLoader


logger = logging.getLogger(__name__)

class ModelLoaderUtils:
    """
    llm_utils Class

    Purpose:
        A utility class for loading Large Language Models (LLMs) based on the provided model name.
        This class supports multiple frameworks, such as Azure and Vertex AI, ensuring a seamless 
        integration with various LLM providers.

    Methods:
        - load_model: Dynamically loads and initializes the appropriate LLM based on the model name.
    """

    @staticmethod
    def load_model(model_name, temperature, max_tokens, top_p):
        """
        Loads the appropriate LLM (Large Language Model) based on the provided model name.

        Args:
            model_name (str): The name of the LLM model to load.
                              Supported options include "gpt-4o" for Azure and others for Vertex AI.

        Returns:
            object: The initialized LLM object ready for inference.

        Raises:
            ValueError: If the provided model name is not supported.

        Example Usage:
            model = llm_utils.load_model("gpt-4o")
        """
        if model_name == "gpt-4o":
            # Load Azure GPT-4 optimized model
            return AzureModelLoader.chat_gpt_llm_gpt_4o(temperature=temperature, max_tokens=max_tokens, top_p=top_p)
        elif model_name == "demo-gpt-4o":
            return AzureModelLoader.chat_gpt_demo_llm_gpt_4o(temperature=temperature, max_tokens=max_tokens, top_p=top_p)
        else:
            # Load model using Vertex AI
            return VertexAIGenAIModelLoader.get_google_vertexai_models(model_name=model_name, temperature=temperature, max_tokens=max_tokens, top_p=top_p)