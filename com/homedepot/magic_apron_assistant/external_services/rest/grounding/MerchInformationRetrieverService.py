import logging
from typing import List, Annotated

from pydantic import Field

from com.homedepot.magic_apron_assistant.utils.common_utils.VantageTokenManager import VantageTokenManager
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)


class MerchInformationRetrieverService:

    @staticmethod
    async def get_information_documents(query: str, doc_ids: List, top_n: int = 5, doc_type: str = "policy"):

        def _build_retrieval_payload(query: str, doc_ids: List, service_config: dict, doc_type: str = "policy",
                                     top_n: int = 5):
            payload_base_request = {
                "query": query,
                "parent_chunks_params": {},
                "neigh_count": service_config.get("neigh_count", top_n),
                "embedding_type": service_config.get("embedding_type", "hybrid"),
                "rerank_flag": "1"
            }

            if doc_type == "policy":
                if doc_ids and isinstance(doc_ids, list):
                    payload_base_request["filters"] = [
                        {
                            "name": "doc_category",
                            "allow_list": ["content_webpage"]
                        },
                        {
                            "name": "doc_id",
                            "allow_list": doc_ids
                        }
                    ]
                    logger.debug(f"Content Webpage Retrieval Payload Filters: {payload_base_request['filters']}")
            else:
                logger.error(f"Invalid retrieval doc_type: {doc_type}")
                raise ValueError(f"Invalid retrieval doc_type: {doc_type}")

            return payload_base_request

        logger.info(
            f"Getting documents from vector store for query: {query} | doc_ids: {doc_ids} | doc_type: {doc_type}")
        try:

            merch_ret_config = ConfigurationManagerUtils.get_service_settings("merch-ret-vectorstore")
            timeout_config = merch_ret_config.get("timeout_config", {})
            service_config = merch_ret_config.get(doc_type, {})

            timeout = {
                'total': timeout_config.get("timeout_total", 3),  # absolute maximum timeout for the entire request
                'connect': timeout_config.get("timeout_connect", 1),  # maximum time to establish a connection
                'sock_read': timeout_config.get("timeout_read", 2),  # maximum time to wait for data after sending
                'sock_connect': timeout_config.get("timeout_socket", 1)  # maximum time to establish a socket connection
            }

            url = ConfigurationManagerUtils.get_service_url("merch-ret-vectorstore")
            headers = await VantageTokenManager.get_authentication_headers("merch-ret-vectorstore")

            json_payload = _build_retrieval_payload(query, doc_ids, service_config, doc_type, top_n)
            response = await AsyncHttpClient.fetch_data(url, payload=json_payload,
                                                        headers=headers, verify=True, timeout=timeout)
            response_data = response.json()
            response_str = str(response_data)
            if len(response_str) > 200:
                preview = response_str[:100] + " ... " + response_str[-100:]
            else:
                preview = response_str
            logger.info(f"Retrieved documents for {doc_type} | query: {query}, response: {preview}")
            return response_data

        except Exception as e:
            logger.error(
                f"Error retrieving documents from vector store for {doc_type} | query: {query} | doc_ids: {doc_ids} | Error: {str(e)}")
            return None

    @staticmethod
    def _format_homeservice_context(content: str, service_url: str, service_title: str, enrich_data: bool) -> str:
        """
        Helper method to format service context with URL and title.

        Args:
            content: The content to format
            service_url: The service URL
            service_title: The service title
            enrich_data: Whether to use enriched format

        Returns:
            Formatted context string
        """
        if enrich_data:
            return f"Service URL: {service_url}\nService Title: {service_title}\n{content}"
        else:
            return f"{service_url}\n{service_title}\n{content}"

    @staticmethod
    async def get_home_services_vector_store_details(
            question: Annotated[str, Field(description="A user-provided question about home services")],
            enrichChunkData: bool = True, top_n: int = 5
    ):
        try:
            # Normalize inputs to string format for Gemini compatibility
            query = str(question)

            merch_ret_config = ConfigurationManagerUtils.get_service_settings("merch-ret-vectorstore")
            timeout_config = merch_ret_config.get("timeout_config", {})
            service_config = merch_ret_config.get("homeservices", {})

            # Log the request
            logger.info(f"Fetching Home Services vector store details for Question: {question}")
            payload = {
                "query": query,
                "filters": [
                    {
                        "name": "doc_category",
                        "allow_list": [
                            "home_services"
                        ]
                    }
                ],
                "parent_chunks_params": {},
                "rerank_flag": "1",
                "neigh_count": service_config.get("neigh_count", top_n),
                "embedding_type": service_config.get("embedding_type", "hybrid")
            }
            headers = {
                'Content-Type': 'application/json'
            }

            url = ConfigurationManagerUtils.get_service_url("merch-ret-vectorstore")
            headers = await VantageTokenManager.get_authentication_headers("merch-ret-vectorstore")

            timeout = {
                'total': timeout_config.get("timeout_total", 3),  # absolute maximum timeout for the entire request
                'connect': timeout_config.get("timeout_connect", 1),  # maximum time to establish a connection
                'sock_read': timeout_config.get("timeout_read", 2),  # maximum time to wait for data after sending
                'sock_connect': timeout_config.get("timeout_socket", 1)  # maximum time to establish a socket connection
            }

            response_merch_ret = await AsyncHttpClient.fetch_data(url, payload, headers=headers,
                                                                  timeout=timeout)
            response_data = response_merch_ret.json()

            if not response_data.get("child_chunks") or not response_data.get("parent_chunks"):
                logger.warning(f"Empty vector store response for query: {question}")
                return ""

            # Extract first child chunk key
            first_child_key = next(iter(response_data["child_chunks"]))
            first_child = response_data["child_chunks"][first_child_key]

            # Extract service_id from the child key (e.g., "01575162c#0000#0002" -> "01575162c")
            service_id = first_child_key.split("#")[0]

            # Find matching parent chunk (e.g., "01575162c#0000")
            matching_parent_key = None
            for parent_key in response_data["parent_chunks"]:
                if parent_key.startswith(service_id + "#"):
                    matching_parent_key = parent_key
                    break

            parent_details = response_data["parent_chunks"][matching_parent_key][
                "docdetails"] if matching_parent_key else None

            # Add ?vfrom=magicapron to service URL
            service_url = parent_details["service_url"] if parent_details else None
            if service_url and enrichChunkData:
                service_url += "?vfrom=magicapron"

            # Build the context with service info at the start
            child_content = first_child.get("content", "")
            parent_context = response_data.get("parent_chunks", {}).get(matching_parent_key, {}).get("context", "")

            # Format the final context using helper method
            formatted_child_content = MerchInformationRetrieverService._format_homeservice_context(
                child_content,
                service_url if service_url else parent_details.get("service_url", ""),
                parent_details.get("service_title", "") if parent_details else "",
                enrichChunkData
            )
            formatted_parent_context = MerchInformationRetrieverService._format_homeservice_context(
                parent_context,
                service_url if service_url else parent_details.get("service_url", ""),
                parent_details.get("service_title", "") if parent_details else "",
                enrichChunkData
            )

            # Build result
            result = {
                "child_chunk": {
                    "context": formatted_child_content,
                    "service_title": parent_details["service_title"],
                    "service_url": service_url
                },
                "parent_chunk": {
                    "context": formatted_parent_context,
                    "service_title": parent_details["service_title"],
                    "service_url": service_url
                }
            }
            results = result["parent_chunk"]["context"]
            logger.info(
                f"Retrieved Home Services vector store details successfully. :: {str(results)[:110] + '...' if len(str(results)) > 110 else str(results)}")
            return results
        except Exception as e:
            logger.error(f"Error fetching Home Services vector store details: {str(e)}", exc_info=True)
            return ""