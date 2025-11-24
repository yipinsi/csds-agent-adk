"""Create a RAG Corpus, Import Files, and Generate a response."""

import argparse
import json
import os
from pathlib import Path
from .ds_util import process_documents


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
        choices=['dev', 'stage', 'prod'],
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

    bucket_name = config.get('gcs','')
    project = config.get('project','')
    structured = config.get('structured', True)

    # Validate required parameters

    process_documents(
        bucket_name=bucket_name,
        project=project,
        location=args.location,
        data_store_id=args.data_store_id,
        sync_type=args.sync_type,
        structured=structured
    )


if __name__ == '__main__':
    main()