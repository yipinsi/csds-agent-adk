"""
Remote tool stubs for arch2_postsale_entry_tool.
Wire these to the deployed APIs when endpoints are available.
"""


async def ask_presale_agent(
    query: str,
    store_id: str = "121",
    store_zip: str = "30339",
) -> str:
    """
    Call the deployed Magic Apron Assistant (MAA) API for product discovery.

    Args:
        query:     The customer's product or project question.
        store_id:  Home Depot store ID for local availability context.
        store_zip: ZIP code of the customer's preferred store.

    Returns:
        A plain-text answer from the presale agent.

    TODO: Replace the NotImplementedError with an actual HTTP call once the
          MAA endpoint and auth token are available.  Example sketch:

          async with aiohttp.ClientSession() as session:
              resp = await session.post(
                  os.environ["MAA_API_URL"],
                  json={"query": query, "store_id": store_id, "zip": store_zip},
                  headers={"Authorization": f"Bearer {os.environ['MAA_API_TOKEN']}"},
              )
              data = await resp.json()
              return data["response"]
    """
    raise NotImplementedError(
        "ask_presale_agent: wire to deployed MAA API endpoint. "
        "Set MAA_API_URL and MAA_API_TOKEN env vars."
    )
