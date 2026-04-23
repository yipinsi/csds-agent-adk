import logging
from typing import List, Optional
from google.cloud import bigtable
from google.cloud import aiplatform
from google.cloud.bigtable.row_set import RowSet
from vertexai.language_models import TextEmbeddingInput, TextEmbeddingModel
from google.cloud.aiplatform.matching_engine.matching_engine_index_endpoint import Namespace
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)

class VectorSearch:

    @staticmethod
    def embed_text(text: str, task: str = "RETRIEVAL_DOCUMENT", model_name: str = "text-embedding-004",
                   dimensionality: Optional[int] = 768) -> List[List[float]]:

        model = TextEmbeddingModel.from_pretrained(model_name)
        input_embed = TextEmbeddingInput(text, task)
        kwargs = dict(output_dimensionality=dimensionality) if dimensionality else {}
        embeddings = model.get_embeddings([input_embed], **kwargs)
        return embeddings[0].values

    @staticmethod
    def vector_search_find_neighbors(
            project: str,
            location: str,
            index_endpoint_name: str,
            deployed_index_id: str,
            queries: List[List[float]],
            num_neighbors: int,
            metadata: List
    ):
        """Query the vector search index.

        Args:
            project (str): Required. Project ID
            location (str): Required. The region name
            index_endpoint_name (str): Required. Index endpoint to run the query
            against.
            deployed_index_id (str): Required. The ID of the DeployedIndex to run
            the queries against.
            queries (List[List[float]]): Required. A list of queries. Each query is
            a list of floats, representing a single embedding.
            num_neighbors (int): Required. The number of neighbors to return.
        """
        # Initialize the Vertex AI client
        aiplatform.init(project=project, location=location)

        # Create the index endpoint instance from an existing endpoint.
        my_index_endpoint = aiplatform.MatchingEngineIndexEndpoint(
            index_endpoint_name=index_endpoint_name
        )
        resp = None
        try:
            # Query the index endpoint for the nearest neighbors.
            resp = my_index_endpoint.find_neighbors(
                deployed_index_id=deployed_index_id,
                queries=queries,
                num_neighbors=num_neighbors,
                filter=metadata
                #
            )
            return resp[0]
        except Exception as e:
            resp = []
            return resp




    @staticmethod
    def get_qna_data(oms_id, question):

        question_vector = VectorSearch.embed_text(question)
        metadata = [
            # Namespace(name="QUESTION_ID", allow_tokens=["1000131"]),
            # Namespace(name="ANSWER_ID", allow_tokens=["1644934"]),
            # Namespace(name="SUP_SKU_OMS_ID", allow_tokens=["202618187"]),
            Namespace(name="PRODUCT_ID", allow_tokens=[str(oms_id)])
        ]

        qna_data =  VectorSearch.vector_search_find_neighbors(
            project=Constants.PROJECT_ID,
            location= Constants.LOCATION,
            index_endpoint_name=ConfigurationManagerUtils.get_vector_search_endpoint(),
            deployed_index_id=Constants.QNA_ID,
            queries=[question_vector],
            num_neighbors=5,
            metadata=metadata
        )

        qna_val = None
        # get the qna final_output
        if qna_data == []:
            return qna_val
        else:
            ids = []
            for qna in qna_data:
                ids.append(qna.id)

            # Configure Bigtable client
            client = bigtable.Client(project=Constants.PROJECT_ID, admin=True)
            instance = client.instance(Constants.INSTANCE_ID)
            table = instance.table(Constants.TABLE_ID)

            # Create a RowSet to match the row keys
            row_set = RowSet()
            for id in ids:
                row_set.add_row_key(id.encode("utf-8"))

            # Read rows from Bigtable using the RowSet
            rows = table.read_rows(row_set=row_set)
            rows.consume_all()

            qna_val = []
            # Process the rows
            for row in rows.rows.values():
                for column_family_id, columns in row.cells.items():
                    if b'content' in columns:
                        qna_val.append(columns[b'content'][0].value)
                    else:
                        pass
        logger.info(f"Vector Search Data for omsid :: {oms_id}, Response is ::: {qna_val} ")
        return qna_val
