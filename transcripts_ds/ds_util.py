import json
import re
from google.cloud import storage
from google.api_core.client_options import ClientOptions
from google.cloud import discoveryengine_v1 as discoveryengine

LONG_RUN_TIMEOUT = 3600

def is_file(name:str):
    if re.search("^.*\\/$", name):
        return False
    return True

def get_engine_client(location:str):
    client_options = (
        ClientOptions(api_endpoint=f"{location}-discoveryengine.googleapis.com")
        if location != "global"
        else None
    )

    # Create a client
    return discoveryengine.EngineServiceClient(client_options=client_options)

def get_ds_config_from_file(file_path:str):
    with open(file_path) as conf_f:
        return json.load(conf_f)


# datastore document import
def get_existing_bucket_blobs(bucket):
    return [blob for blob in bucket.list_blobs() if is_file(blob.name)]

def get_type_from_str(type:str):
    if type.upper() == 'FULL':
        return discoveryengine.ImportDocumentsRequest.ReconciliationMode.FULL
    return discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL

def document_load(project_id: str, location:str, data_store_id:str, gcs_uris:list, sync_type:str, structured:bool = True):
    #  For more information, refer to:
    # https://cloud.google.com/generative-ai-app-builder/docs/locations#specify_a_multi-region_for_your_data_store
    client_options = (
        ClientOptions(api_endpoint=f"{location}-discoveryengine.googleapis.com")
        if location != "global"
        else None
    )

    # Create a client
    client = discoveryengine.DocumentServiceClient(client_options=client_options)

    # The full resource name of the search engine branch.
    # e.g. projects/{project}/locations/{location}/dataStores/{data_store_id}/branches/{branch}
    parent = client.branch_path(
        project=project_id,
        location=location,
        data_store=data_store_id,
        branch="default_branch",
    )
    print('is structured', structured)
    request = discoveryengine.ImportDocumentsRequest(
        parent=parent,
        gcs_source=discoveryengine.GcsSource(
            # Multiple URIs are supported
            input_uris=gcs_uris,
            data_schema="csv" if structured else "document",
        ),
        # TODO this should be provided by the file
        auto_generate_ids=True if structured else False,
        # Options: `FULL`, `INCREMENTAL`
        reconciliation_mode=get_type_from_str(sync_type),
    )

    # Make the request
    operation = client.import_documents(request=request)

    print(f"Waiting for operation to complete: {operation.operation.name}")
    response = operation.result()

    # After the operation is complete,
    # get information from operation metadata
    metadata = discoveryengine.ImportDocumentsMetadata(operation.metadata)

    # Handle the response
    print(response)
    print(metadata)

def process_documents(bucket_name:str, project:str, location:str, data_store_id:str, sync_type:str, structured:bool):
    storage_client = storage.Client()
    bucket = storage_client.bucket(bucket_name)
    file_blobs = get_existing_bucket_blobs(bucket)
    files = [re.sub(r'\/\d+$','', b.id) for b in file_blobs]
    gcs_uris = [f'gs://{file_name}' for file_name in files]
    document_load(project, location, data_store_id, gcs_uris, sync_type, structured)