import logging
import os
from typing import Any, Dict, List

from google.cloud import discoveryengine_v1 as discoveryengine

logger = logging.getLogger(__name__)

def get_search_client():
    """Initialize and return a Vertex AI Search client.

    Returns:
        SearchServiceClient: Configured search client
    """
    return discoveryengine.SearchServiceClient()


def search_user_motivations(
    query: str,
    project_id: str,
    location: str = "global",
    data_store_id: str = "transcript-policy-qa_1759866501578",
    max_results: int = 3
) -> List[Dict[str, Any]]:
    """Search the Vertex AI data store for similar customer service cases.

    Args:
        query: The search query (user intent + motivation)
        project_id: GCP project ID
        location: Data store location (default: "global")
        data_store_id: Data store ID
        max_results: Maximum number of results to return

    Returns:
        List of search results with document data
    """
    try:
        client = get_search_client()

        # Build the serving config path
        # Format: projects/{project}/locations/{location}/collections/default_collection/dataStores/{data_store}/servingConfigs/default_config
        serving_config = client.serving_config_path(
            project=project_id,
            location=location,
            data_store=data_store_id,
            serving_config="default_config",
        )

        logger.info(f"Querying Vertex AI Search with: {query}")
        logger.info(f"Serving config: {serving_config}")

        # Create simple search request for structured/unstructured data store
        request = discoveryengine.SearchRequest(
            serving_config=serving_config,
            query=query,
            page_size=max_results,
        )

        # Execute search
        response = client.search(request)

        # Parse results
        results = []
        for result in response.results:
            doc_data = {
                "id": result.id,
                "document": result.document,
            }

            # Extract structured data if available
            if result.document.struct_data:
                doc_data["struct_data"] = dict(result.document.struct_data)

            # Extract derived struct data (computed fields)
            if result.document.derived_struct_data:
                doc_data["derived_struct_data"] = dict(result.document.derived_struct_data)

            results.append(doc_data)

        logger.info(f"Retrieved {len(results)} results from Vertex AI Search")
        return results

    except Exception as e:
        logger.error(f"Error querying Vertex AI Search: {e}", exc_info=True)
        return []


def format_search_results(results: List[Dict[str, Any]]) -> str:
    """Format search results for agent consumption.

    The data store contains Q&A pairs where:
    - question: Customer scenario/question
    - answer: Policy guidance and recommended action

    Args:
        results: List of search results from Vertex AI

    Returns:
        Formatted string with similar cases
    """
    if not results:
        return (
            'RESULTS ERR: I am struggling to understand. Please provide more details '
            'about your reason for contacting The Home Depot so I can assist better.'
        )

    response_parts = []
    for i, result in enumerate(results[:3], 1):
        # Extract Q&A fields from the document
        struct_data = result.get("struct_data", {})
        derived_data = result.get("derived_struct_data", {})

        # Get question and answer from data store
        question = struct_data.get("question", "No scenario available")
        answer = struct_data.get("answer", "No guidance available")
        relevance_score = derived_data.get("relevanceScore", 0.0)

        # Format as similar case guidance
        response_parts.append(
            f"Similar Case {i} (Relevance: {relevance_score:.2f}):\n"
            f"  Customer Situation: {question}\n"
            f"  Policy & Action: {answer}\n"
        )

    return "\n".join(response_parts)
