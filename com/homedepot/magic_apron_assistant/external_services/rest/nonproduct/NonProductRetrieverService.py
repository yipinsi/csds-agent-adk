from typing import List

import requests
import logging
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.constants import FeatureSwitch
logger = logging.getLogger(__name__)

class NonProductRetrieverService:

    @staticmethod
    async def retrieve_non_products(query: str, omsids: List, top_n: int = 5, doc_type: str = "pdf"):
        """
        Retrieves product document information based on the provided query and product IDs.
        
        Args:
            query (str): The search query.
            omsids (List): List of product IDs to filter the search.
            top_n (int): The number of top neighbors to retrieve (default is 5).
            doc_type (str): The type of document to search for (E.g "pdf", "qna", default is "pdf").
                - "pdf": Retrieves PDF documents.
                - "qna": Retrieves Q&A documents.
            
        Returns:
            dict: The response from the non-product retrieval service.
        """

        def _build_retrieval_payload(query: str, omsids: List, doc_type: str = "pdf", top_n: int = 5):
            payload_config = ConfigurationManagerUtils.get_service_settings("non-product-vectorstore").get(doc_type,
                                                                                                           {})
            payload_base_request = {
                "query": query,
                "parent_chunks_params": {
                    "size": payload_config.get("size", 100),
                    "before": payload_config.get("before", 1),
                    "after": payload_config.get("after", 1),
                    "table_before": payload_config.get("table_before", 2),
                    "table_after": payload_config.get("table_after", 2)
                },
                "neigh_count": payload_config.get("neigh_count", top_n),
                "embedding_type": payload_config.get("embedding_type", "hybrid")
            }

            if doc_type == "qna":
                if omsids and type(omsids) == list:
                    payload_base_request["filters"] = [{"name": "product_ids", "allow_list": omsids},
                                                       {"name": "doc_category", "allow_list": ["QA"]}, 
                                                       # Note doc_category filter in the input payload refers to doc_type (pdf, qna), not the actual doc_category (installation, manual, etc.)
                                                       ]
            elif doc_type == "pdf":
                if omsids and type(omsids) == list:
                    payload_base_request["filters"] = [{"name": "product_ids", "allow_list": omsids},
                                                       {"name": "doc_category", "deny_list": ["QA"]}
                                                       ]
            else:
                logger.error(f"Invalid retrieval doc_type: {doc_type}")
                raise ValueError(f"Invalid retrieval doc_type: {doc_type}")

            return payload_base_request


        logger.info(f"Getting product documents from vectorstore for query: {query} | productid: {omsids} | doc_type: {doc_type}")
        url = ConfigurationManagerUtils.get_service_url(service_name="non-product-vectorstore")
        service_config = ConfigurationManagerUtils.get_service_settings("non-product-vectorstore").get(doc_type, {})
        headers = {'Content-Type': 'application/json'}
        timeout = {
                'total': service_config.get("timeout_total"),  # absolute maximum timeout for the entire request
                'connect':service_config.get("timeout_connect") ,  # maximum time to establish a connection
                'sock_read': service_config.get("timeout_read"),  # maximum time to wait for data after sending
                'sock_connect': service_config.get("timeout_socket")  # maximum time to establish a socket connection
            }

        try:
            json_payload = _build_retrieval_payload(query, omsids, doc_type, top_n)
            response = await AsyncHttpClient.fetch_data(url, payload=json_payload,
                                                                    headers=headers, verify=True, timeout=timeout)
            return response.json()

        except Exception as e:
            logger.error(f"Error fetching non-product for query:{query}, omsid: {omsids} | error: {e} ")
            return None

