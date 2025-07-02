"""This module contains tools for the resolutions agent."""

import os

from google.adk.tools.retrieval.vertex_ai_rag_retrieval import (
    VertexAiRagRetrieval,
)
from vertexai.preview import rag

get_step_by_step_instructions = VertexAiRagRetrieval(
    name='get_step_by_step_instructions',
    description=(
        'Use this tool to retrieve step-by-step instructions for a specific '
        'user task.'
    ),
    rag_resources=[
        rag.RagResource(
            # please fill in your own rag corpus
            # here is a sample rag corpus for testing purpose
            # e.g. projects/123/locations/us-central1/ragCorpora/456
            rag_corpus=os.environ.get('RAG_CORPUS')
        )
    ],
    similarity_top_k=10,
    vector_distance_threshold=0.1,
)
