import logging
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
    engine_id: str = "adk_policies_app_schema",
    max_results: int = 3,
    filters: str = None
) -> List[Dict[str, Any]]:
    """Search the Vertex AI data store for similar customer service cases.

    Uses schema-controlled data store with 8 enriched fields (ALL RETRIEVABLE):
    - SEARCHABLE + RETRIEVABLE (3): user_request, expert_primary_intent, summary
    - INDEXABLE + RETRIEVABLE (2): policy_applied, policy_category (for filtering)
    - RETRIEVABLE ONLY (3): policy_details, action_taken, expert_reasoning

    All 8 fields are returned in search results. The distinction is:
    - 3 fields are indexed for full-text search
    - 2 fields are indexed for filtering/faceting
    - 3 fields are returned but not indexed
    - ALL fields are retrievable

    Args:
        query: The search query (user intent + motivation)
        project_id: GCP project ID
        location: Engine location (default: "global")
        engine_id: Search engine ID (wraps the data store)
        max_results: Maximum number of results to return
        filters: Optional filter expression (e.g., 'policy_category:"General Policy"')

    Returns:
        List of search results with all 8 enriched fields in struct_data
    """
    try:
        client = get_search_client()

        # Build the engine config path
        # Format: projects/{project}/locations/{location}/collections/default_collection/engines/{engine}/servingConfigs/default_config
        serving_config = (
            f'projects/{project_id}/locations/{location}/collections/default_collection/'
            f'engines/{engine_id}/servingConfigs/default_config'
        )

        logger.info(f"Querying Vertex AI Search with: {query}")
        logger.info(f"Engine: {engine_id}")
        if filters:
            logger.info(f"Filters: {filters}")

        # Create search request for schema-controlled structured data store
        request = discoveryengine.SearchRequest(
            serving_config=serving_config,
            query=query,
            page_size=max_results,
        )

        # Add filter if provided (useful for policy_category or policy_applied filtering)
        if filters:
            request.filter = filters

        # Execute search
        response = client.search(request)

        # Parse results
        results = []
        for result in response.results:
            doc_data = {
                "id": result.id,
                "document": result.document,
            }

            # Extract structured data (contains all 8 retrievable fields)
            if result.document.struct_data:
                doc_data["struct_data"] = dict(result.document.struct_data)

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

    The data store contains enriched customer service transcripts with 8 fields:
    - user_request: Customer's original question/situation
    - expert_primary_intent: Expert's understanding of customer intent
    - summary: Overview of the interaction
    - policy_applied: Which policy was used
    - policy_category: Category of policy
    - policy_details: Detailed policy guidance
    - action_taken: Actions performed to resolve
    - expert_reasoning: Expert's analysis of the situation

    Args:
        results: List of search results from Vertex AI

    Returns:
        Formatted string with similar cases for agent to learn from
    """
    if not results:
        return (
            'RESULTS ERR: I am struggling to understand. Please provide more details '
            'about your reason for contacting The Home Depot so I can assist better.'
        )

    response_parts = []
    for i, result in enumerate(results[:3], 1):
        # Extract all 8 enriched fields from the document
        struct_data = result.get("struct_data", {})
        derived_data = result.get("derived_struct_data", {})

        # Get all available fields
        user_request = struct_data.get("user_request", "")
        expert_intent = struct_data.get("expert_primary_intent", "")
        summary = struct_data.get("summary", "")
        policy_applied = struct_data.get("policy_applied", "")
        policy_category = struct_data.get("policy_category", "")
        policy_details = struct_data.get("policy_details", "")
        action_taken = struct_data.get("action_taken", "")
        expert_reasoning = struct_data.get("expert_reasoning", "")

        relevance_score = derived_data.get("relevanceScore", 0.0)

        # Format similar case
        case_parts = [
            f"Similar Case {i} (Relevance: {relevance_score:.2f}):"
        ]

        # Customer scenario
        if user_request:
            case_parts.append(f"  Customer Request: {user_request}")

        if expert_intent:
            case_parts.append(f"  Understood Intent: {expert_intent}")

        # Policy information
        if policy_applied:
            policy_info = f"  Policy Applied: {policy_applied}"
            if policy_category:
                policy_info += f" ({policy_category})"
            case_parts.append(policy_info)

        if policy_details:
            case_parts.append(f"  Policy Guidance: {policy_details}")

        # Resolution
        if action_taken:
            case_parts.append(f"  Action Taken: {action_taken}")

        # Expert analysis (helps agent understand reasoning)
        if expert_reasoning:
            case_parts.append(f"  Expert Analysis: {expert_reasoning}")

        # Add summary if no other fields available
        if not any([user_request, policy_details, action_taken]) and summary:
            case_parts.append(f"  Summary: {summary}")

        response_parts.append("\n".join(case_parts))

    return "\n\n".join(response_parts)
