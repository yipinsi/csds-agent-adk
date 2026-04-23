import logging
import asyncio
import json
from typing import Optional, Dict, Any

from google.adk.tools.google_tool import GoogleTool
from vertexai.generative_models import grounding

from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks
from com.homedepot.magic_apron_assistant.external_services.rest.nonproduct.NonProductRetrieverService import NonProductRetrieverService

logger = logging.getLogger(__name__)


class ProjectGuideUtils:
    """
    Utility class for handling project guide details without LLM calls.
    Checks for product PDF existence and falls back to Google search retrieval.
    """
    
    @staticmethod
    async def get_project_guide_details(oms_id: str, question: str) -> str:
        """
        Retrieves project guide details by first checking for product PDFs,
        then falling back to Google search retrieval if no PDFs exist.
        
        Args:
            oms_id (str): The OMS ID of the product
            question (str): The user's question about the project
            
        Returns:
            str: Project guide information from PDF or Google search
        """
        try:
            logger.info(f"Fetching project guide details for OMS_ID: {oms_id}, Question: {question}")
            
            # First, check if product PDF exists
            pdf_results = await ProjectGuideUtils._check_product_pdf(oms_id, question)
            
            if pdf_results:
                logger.info(f"Found product PDF for OMS_ID: {oms_id}, using PDF content")
                return pdf_results
            else:
                logger.info(f"No product PDF found for OMS_ID: {oms_id}, using Google search retrieval")
                return await ProjectGuideUtils._get_google_search_results(question)
                
        except Exception as e:
            logger.error(f"Error in get_project_guide_details: {str(e)}", exc_info=True)
            return f"Unable to retrieve project guide information. Error: {str(e)}"
    
    @staticmethod
    async def _check_product_pdf(oms_id: str, question: str) -> Optional[str]:
        """
        Checks if product PDF exists and retrieves relevant content.
        
        Args:
            oms_id (str): The OMS ID of the product
            question (str): The user's question
            
        Returns:
            Optional[str]: PDF content if found, None otherwise
        """
        try:
            # Check if PDF vector store feature is enabled
            if not await RehubConfigOrchestrator.is_feature_switch_enabled(FeatureSwitch.NON_PRODUCT_VECTORSTORE_PDF_ENABLED):
                logger.info("PDF vector store feature is disabled")
                return None
            
            # Retrieve PDF content from vector store
            pdf_results = await NonProductRetrieverService.retrieve_non_products(
                query=question, 
                omsids=[oms_id], 
                doc_type="pdf"
            )
            
            if not pdf_results:
                return None
                
            # Extract and format PDF content
            pdf_content = ProjectGuideUtils._extract_pdf_content(pdf_results)
            
            if pdf_content:
                logger.info(f"Successfully retrieved PDF content for OMS_ID: {oms_id}")
                return pdf_content
            else:
                logger.info(f"No relevant PDF content found for OMS_ID: {oms_id}")
                return None
                
        except Exception as e:
            logger.error(f"Error checking product PDF: {str(e)}", exc_info=True)
            return None
    
    @staticmethod
    def _extract_pdf_content(pdf_results: Dict[str, Any]) -> str:
        """
        Extracts and formats PDF content from the vector store results.
        
        Args:
            pdf_results (Dict[str, Any]): Raw PDF results from vector store
            
        Returns:
            str: Formatted PDF content
        """
        try:
            pdf_content_context_chunks = ""
            
            if pdf_results and isinstance(pdf_results, dict):
                pdf_parent_chunks = pdf_results.get("parent_chunks", {})
                
                if pdf_parent_chunks and isinstance(pdf_parent_chunks, dict):
                    for chunk_id, chunk_value in pdf_parent_chunks.items():
                        if isinstance(chunk_value, dict):
                            context = chunk_value.get("context", "")
                            if context:
                                pdf_content_context_chunks += context + "\n\n"
            
            return pdf_content_context_chunks.strip()
            
        except Exception as e:
            logger.error(f"Error extracting PDF content: {str(e)}", exc_info=True)
            return ""
    
    @staticmethod
    async def _get_google_search_results(question: str) -> str:
        """
        Retrieves project guide information using Google search retrieval.
        
        Args:
            question (str): The user's question about the project
            
        Returns:
            str: Google search results formatted for project guide
        """
        try:
            # Create Google search tool based on available capabilities
            # Note: This is a placeholder - actual implementation would depend on
            # how you want to handle Google search results without LLM processing
            
            logger.info(f"Using Google search retrieval for question: {question}")

            # Create the Google Search Retrieval tool
            google_search_tool: GoogleTool = GoogleTool.from_google_search_retrieval(
                grounding.GoogleSearchRetrieval()
            )

            # The ADK .call(...) is synchronous; run it in a thread to avoid blocking the event loop.
            result: Dict[str, Any] = await asyncio.to_thread(
                google_search_tool.call,
                {"query": question}
            )

            try:
                payload = json.dumps(result, ensure_ascii=False)
            except Exception:
                payload = str(result)

            
            # For now, return a message indicating Google search was used
            # In a real implementation, you would:
            # 1. Use the appropriate Google search tool
            # 2. Process the results
            # 3. Return formatted information
            
            # return f"Project guide information retrieved via Google search for: {question}. " \
            #        f"Please refer to Home Depot's project guides and tutorials for detailed instructions."

            return payload
                   
        except Exception as e:
            logger.error(f"Error in Google search retrieval: {str(e)}", exc_info=True)
            return "Unable to retrieve project guide information from Google search."
    
    # @staticmethod
    # async def get_google_search_tool(model_name: str = "flash025"):
    #     """
    #     Creates the appropriate Google search tool based on the model name.
    #
    #     Args:
    #         model_name (str): The name of the model being used
    #
    #     Returns:
    #         Tool: Google search tool instance
    #     """
    #     try:
    #         if model_name.startswith("flash"):
    #             # Gemini 2.0+ google search grounding
    #             return VertexTool(google_search={})
    #         else:
    #             # Gemini 1.5 google search grounding
    #             return GoogleTool.from_google_search_retrieval(grounding.GoogleSearchRetrieval())
    #
    #     except Exception as e:
    #         logger.error(f"Error creating Google search tool: {str(e)}", exc_info=True)
    #         return None
