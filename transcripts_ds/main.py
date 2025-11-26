"""Create a RAG Corpus, Import Files, and Generate a response."""

import argparse
import json
from pathlib import Path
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
            data_schema="custom" if structured else "document",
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

def get_bucket_path(gcs_path:str):
    if '/' in gcs_path:
        parts = gcs_path.split('/')
        return parts[0], '/'.join(parts[1:])
    return gcs_path, None

def process_documents(gcs_path:str, project:str, location:str, data_store_id:str, sync_type:str, structured:bool = True):
    storage_client = storage.Client()
    bucket_name_only, file_path = get_bucket_path(gcs_path)
    print('bucket_name_only', bucket_name_only, 'file_path', file_path)
    bucket = storage_client.bucket(bucket_name_only)
    file_blobs = get_existing_bucket_blobs(bucket)
    files = [re.sub(r'\/\d+$','', b.id) for b in file_blobs]
    print('files found:', files)
    if file_path:
        # Filter files that contain the specified path (e.g., "data/")
        files = [f for f in files if f'/{file_path}/' in f or f.endswith(f'/{file_path}')]
        print('sub files found:', files)
    gcs_uris = [f'gs://{file_name}' for file_name in files]
    document_load(project, location, data_store_id, gcs_uris, sync_type, structured)

def load_config(env: str) -> dict:
    """Load configuration from conf.json for the specified environment."""
    config_path = Path(__file__).parent / 'conf.json'
    with open(config_path, 'r') as f:
        config = json.load(f)
    
    if env not in config:
        raise ValueError(f"Environment '{env}' not found in conf.json. Available: {', '.join(config.keys())}")
    
    return config[env]


def main():
    parser = argparse.ArgumentParser(
        description='Import documents into Google Cloud Discovery Engine data store'
    )
    parser.add_argument(
        '--env',
        type=str,
        choices=['dv', 'st', 'pr'],
        default='dv',
        help='Environment to use (loads config from conf.json). If provided, overrides individual parameters.'
    )
    parser.add_argument(
        '--bucket-name',
        type=str,
        help='GCS bucket name containing the documents'
    )
    parser.add_argument(
        '--location',
        type=str,
        default='global',
        help='Location for the Discovery Engine (default: global)'
    )
    parser.add_argument(
        '--data-store-id',
        type=str,
        help='Discovery Engine data store ID'
    )
    parser.add_argument(
        '--sync-type',
        type=str,
        choices=['FULL', 'INCREMENTAL'],
        default='INCREMENTAL',
        help='Synchronization mode: FULL or INCREMENTAL (default: INCREMENTAL)'
    )

    
    args = parser.parse_args()
    if not args.data_store_id:
        parser.error("--data-store-id is required (or use --env to load from config)")
    
    # Load config from conf.json if --env is provided
    config = load_config(args.env)
    if not config:
        parser.error(f"Configuration for environment '{args.env}' not found in conf.json")

    project = config.get('project','')
    structured = config.get('structured', True)

    # Validate required parameters

    process_documents(
        gcs_path=args.bucket_name,
        project=project,
        location=args.location,
        data_store_id=args.data_store_id,
        sync_type=args.sync_type,
        structured=structured
    )


if __name__ == '__main__':
    main()