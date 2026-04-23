"""
Remote tool stubs for arch1_planner_tool.
Wire these to the deployed agent API endpoints when available.
"""


async def ask_presale_agent(
    query: str, store_id: str = "121", store_zip: str = "30339"
) -> str:
    """
    Ask the deployed Magic Apron Assistant (presale agent) a product question.

    Use this for: product search, recommendations, specs, project guides,
    fulfillment availability, return policy, or any pre-purchase question.

    Args:
        query: The customer's product-related question or search term.
        store_id: The customer's local store ID (default: "121").
        store_zip: The customer's zip code for delivery/availability (default: "30339").

    Returns:
        str: The presale agent's response.

    TODO: Wire to deployed MAA API endpoint.
          Expected schema: POST /query  { "query": str, "store_id": str, "store_zip": str }
    """
    # TODO: replace with actual HTTP call to deployed presale agent
    raise NotImplementedError(
        "ask_presale_agent: wire to deployed MAA API endpoint. "
        "See arch1_planner_tool/tools/remote_tools.py"
    )
