"""Utility functions for the resolutions agent."""

from google.cloud import aiplatform_v1
from google.protobuf.json_format import MessageToDict

from .occ_api_client import get_order_by_id, apply_order_cancellation, check_cancel_eligibility, search_orders_by_phone

import requests

def get_token(client_id, client_secret, scope, token_url=None):
  if token_url is None:
    token_url = "https://identity.service.homedepot.dev/oauth2/v1/token"
  resp = requests.post(
    token_url,
    data={
      "grant_type": "client_credentials",
      "client_id": client_id,
      "client_secret": client_secret,
      "scope": scope,
    },
  )
  resp.raise_for_status()
  return resp.json()["access_token"]

def read_instructions_from_file(filepath):
    """Reads the content of a file and returns it as a string."""
    with open(filepath, encoding='utf-8') as file:
        return file.read()


def extract_and_concatenate_rag_content(
    retrieval_response: aiplatform_v1.RetrieveContextsResponse,
    separator: str = '\n\n',
) -> str:
    """Extracts and concatenates the text.

    Args:
        retrieval_response (rag.RetrievalResponse): The response object
            obtained from a rag.retrieval_query call.
        separator (str): The string to use to join the retrieved text snippets.
                         Defaults to two newlines.

    Returns:
        str: A single string containing all extracted text snippets,
             concatenated with the specified separator. Returns an empty string
             if no content is retrieved or no snippets are found.
    """
    if not retrieval_response:
        return ''

    retrieval_response_dict = (
        MessageToDict(retrieval_response._pb)
        .get('contexts', {})
        .get('contexts', [])
    )

    retrieved_texts = []
    for i, context in enumerate(retrieval_response_dict):
        retrieved_texts.append(
            f"""Intent, Customer Motivation, Resolution Goals and
            Resolution Guide (step-by-step instructions) Example {i + 1}:
            {context.get('text', '')}\n\n"""
        )

    retrieved_texts = separator.join(retrieved_texts)

    return retrieved_texts
