# paint_agent/backend/data_utils.py

import logging
import pandas as pd
from typing import List
from google.cloud import bigquery
from functools import lru_cache

from com.homedepot.magic_apron_assistant.agents.paint_agent import (
    config,
)
from com.homedepot.magic_apron_assistant.agents.paint_agent.paint_utils.ColorFormatUtils import to_native
logger = logging.getLogger(__name__)

class BigQueryData:
    """
    Handles loading and caching of static data tables from BigQuery.
    """
    _client = None
    paint_catalog_df = pd.DataFrame()
    brand_properties_df = pd.DataFrame()
    sheen_properties_df = pd.DataFrame()

    @classmethod
    def _initialize_client(cls):
        if cls._client is None:
            cls._client = bigquery.Client(project=config.GCP_PROJECT_ID)

    @classmethod
    def load_all_data(cls):
        """Loads all necessary tables into memory."""
        cls._initialize_client()
        try:
            # Load Paint Catalog
            catalog_query = f"""
                SELECT * FROM `{config.GCP_PROJECT_ID}.{config.BIGQUERY_DATASET_ID}.{config.PAINT_CATALOG_TABLE}`
                LIMIT {config.PAINT_CATALOG_RECOMMENDATION_ROWS}
            """
            cls.paint_catalog_df = cls._client.query(catalog_query).to_dataframe()
            logger.info(f"Successfully loaded {len(cls.paint_catalog_df)} rows from paint catalog.")

            # Load Brand Properties (Assuming table name is 'brand_properties' in config)
            brand_query = f"SELECT * FROM `{config.GCP_PROJECT_ID}.{config.BIGQUERY_DATASET_ID}.brand_properties`"
            cls.brand_properties_df = cls._client.query(brand_query).to_dataframe()
            logger.info("Successfully loaded brand properties.")

            # Load Sheen Properties (Assuming table name is 'sheen_properties' in config)
            sheen_query = f"SELECT * FROM `{config.GCP_PROJECT_ID}.{config.BIGQUERY_DATASET_ID}.sheen_properties`"
            cls.sheen_properties_df = cls._client.query(sheen_query).to_dataframe()
            logger.info("Successfully loaded sheen properties.")

        except Exception as e:
            logger.exception("Failed to load one or more tables from BigQuery.", exc_info=True)
            # Ensure dataframes are empty on failure
            cls.paint_catalog_df = pd.DataFrame()
            cls.brand_properties_df = pd.DataFrame()
            cls.sheen_properties_df = pd.DataFrame()

# Initialize data on module load
BigQueryData.load_all_data()

@lru_cache(maxsize=128)
def get_brand_details(brand_name: str) -> dict:
    """
    Retrieves details for a specific brand from the cached DataFrame.
    Returns a dictionary structured for the summary response.
    """
    if BigQueryData.brand_properties_df.empty:
        return {}
    
    brand_info = BigQueryData.brand_properties_df[
        BigQueryData.brand_properties_df["brand"].str.lower() == brand_name.lower()
    ]
    if brand_info.empty:
        return {}
    
    record = brand_info.iloc[0]
    return {
        "brand": record["brand"],
        "description": record["description"],
        "numberOfCoats": int(record["coats"]),
        "image": record.get("image_url", "") # Assuming image_url is a column
    }

@lru_cache(maxsize=32)
def get_sheen_details(sheen_name: str) -> dict:
    """
    Retrieves details for a specific sheen from the cached DataFrame.
    """
    if BigQueryData.sheen_properties_df.empty:
        return {}

    sheen_info = BigQueryData.sheen_properties_df[
        BigQueryData.sheen_properties_df["sheen"].str.lower() == sheen_name.lower()
    ]
    if sheen_info.empty:
        return {}
        
    record = sheen_info.iloc[0]
    return {
        "title": record["sheen"],
        "description": record["description"]
    }


def get_color_by_name(color_name: str) -> dict:
    """
    Retrieves full details for a specific color by name.
    Returns dict with Python native types (not numpy types).
    """
    if BigQueryData.paint_catalog_df.empty:
        return {}
        
    color_info = BigQueryData.paint_catalog_df[
        BigQueryData.paint_catalog_df["color_name"].str.lower() == color_name.lower()
    ]
    if color_info.empty:
        return {}

    # Convert numpy types to Python native types for JSON serialization
    return {k: to_native(v) for k, v in color_info.iloc[0].to_dict().items()}


def get_color_characteristics(brand_name: str = None, sheen_name: str = None) -> List[str]:
    """
    Builds color characteristics list from brand and sheen properties.
    Returns descriptive characteristics based on brand and sheen info from BigQuery tables.
    """
    characteristics = []
    
    # Get brand characteristics
    if brand_name:
        brand_details = get_brand_details(brand_name)
        if brand_details:
            # Add brand-specific characteristics
            desc = brand_details.get("description", "")
            if "durability" in desc.lower():
                characteristics.append("Durable")
            if "stain" in desc.lower():
                characteristics.append("Stain-Resistant")
            if "one coat" in desc.lower():
                characteristics.append("One-Coat Coverage")
            if "value" in desc.lower():
                characteristics.append("Value")
            if "advanced" in desc.lower() or "premium" in desc.lower():
                characteristics.append("Premium")
    
    # Get sheen characteristics
    if sheen_name:
        sheen_details = get_sheen_details(sheen_name)
        if sheen_details:
            desc = sheen_details.get("description", "")
            if "soft" in desc.lower():
                characteristics.append("Soft Finish")
            if "velvety" in desc.lower():
                characteristics.append("Velvety")
            if "pearl" in desc.lower():
                characteristics.append("Pearl-like")
            if "shiny" in desc.lower() or "brilliant" in desc.lower():
                characteristics.append("High Shine")
            if "non-reflective" in desc.lower() or "low sheen" in desc.lower():
                characteristics.append("Low Sheen")
    
    # Default characteristics if none found
    if not characteristics:
        characteristics = ["Neutral"]
    
    return characteristics


def get_brand_description(brand_name: str) -> str:
    """
    Retrieves the description for a specific brand.
    """
    brand_details = get_brand_details(brand_name)
    return brand_details.get("description", "") if brand_details else ""


def get_sheen_description(sheen_name: str) -> str:
    """
    Retrieves the description for a specific sheen.
    """
    sheen_details = get_sheen_details(sheen_name)
    return sheen_details.get("description", "") if sheen_details else ""
