"""Create a RAG Corpus, Import Files, and Generate a response."""

import argparse
from .ds_util import process_documents


def main():
    parser = argparse.ArgumentParser(
        description='Import documents into Google Cloud Discovery Engine data store'
    )
    parser.add_argument(
        '--bucket-name',
        type=str,
        required=True,
        help='GCS bucket name containing the documents'
    )
    parser.add_argument(
        '--project',
        type=str,
        required=True,
        help='Google Cloud project ID'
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
        required=True,
        help='Discovery Engine data store ID'
    )
    parser.add_argument(
        '--sync-type',
        type=str,
        choices=['FULL', 'INCREMENTAL', 'full', 'incremental'],
        default='INCREMENTAL',
        help='Synchronization mode: FULL or INCREMENTAL (default: INCREMENTAL)'
    )
    parser.add_argument(
        '--structured',
        action='store_true',
        default=False,
        help='Flag to indicate if documents are structured (CSV format)'
    )
    
    args = parser.parse_args()
    
    process_documents(
        bucket_name=args.bucket_name,
        project=args.project,
        location=args.location,
        data_store_id=args.data_store_id,
        sync_type=args.sync_type,
        structured=args.structured
    )


if __name__ == '__main__':
    main()