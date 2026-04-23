"""
Color formatting utilities for paint agent.
Handles normalization and formatting of color data structures.
"""

import logging
import pandas as pd
import numpy as np
from typing import Any

logger = logging.getLogger(__name__)


def convert_to_rgb_format(color_value: str) -> str:
    """
    Convert color values to 'rgb(r, g, b)' format for UI consumption.
    
    Supports multiple input formats:
    - '#rrggbb' (hex format)
    - 'r:g:b' (colon-separated)
    - 'rgb(r, g, b)' (already formatted)
    
    Args:
        color_value: Color string in various formats
        
    Returns:
        Color in 'rgb(r, g, b)' format, or original value if conversion fails
    """
    try:
        if not color_value:
            return ""
        if color_value.startswith("rgb("):
            return color_value  # Already in correct format
        if color_value.startswith("#") and len(color_value) == 7:
            r = int(color_value[1:3], 16)
            g = int(color_value[3:5], 16)
            b = int(color_value[5:7], 16)
            return f"rgb({r}, {g}, {b})"
        parts = color_value.split(":")
        if len(parts) == 3:
            r, g, b = [int(p) for p in parts]
            return f"rgb({r}, {g}, {b})"
    except Exception as e:
        logger.warning(f"Failed to convert color value '{color_value}': {e}")
    return color_value  # Return original if conversion fails


def normalize_selected_color(selected_color_raw: dict) -> dict:
    """
    Normalize selected color to match recommended_colors element structure.
    
    This ensures consistent data structure across the API response, with selectedColor
    having the same fields as elements in recommended_colors array.
    
    Args:
        selected_color_raw: Raw color data from state (selected_color_info or selected_color)
        
    Returns:
        Normalized color dict with fields: omsId, brand, name, paintCode, rgb, colorCharacteristics
        Returns None if input is invalid
        
    Example:
        Input: {"color_name": "White Dove", "color_rgb": "255:255:255", "product_id": "123"}
        Output: {"name": "White Dove", "rgb": "rgb(255, 255, 255)", "omsId": "123", ...}
    """
    if not selected_color_raw or not isinstance(selected_color_raw, dict):
        return None
    
    # Get RGB value and convert to proper format
    rgb_val = selected_color_raw.get("color_rgb") or selected_color_raw.get("rgb", "")
    rgb_formatted = convert_to_rgb_format(rgb_val) if rgb_val else ""
    
    return {
        "omsId": selected_color_raw.get("product_id") or selected_color_raw.get("omsId"),
        "brand": selected_color_raw.get("brand") or selected_color_raw.get("brand_name") or "BEHR",
        "name": selected_color_raw.get("color_name") or selected_color_raw.get("name"),
        "paintCode": selected_color_raw.get("color_number") or selected_color_raw.get("paintCode"),
        "rgb": rgb_formatted,
        "colorCharacteristics": selected_color_raw.get("colorCharacteristics")
            or selected_color_raw.get("color_characteristics")
            or [],
        "description": selected_color_raw.get("description") or "",
    }

def to_native(val: Any) -> Any:
    """
    Convert numpy types to Python native types for JSON serialization.
    
    This function handles numpy integer, floating point, boolean types and arrays,
    converting them to their Python equivalents so they can be serialized with json.dumps().
    """
    if isinstance(val, (np.integer, np.int64, np.int32)):
        return int(val)
    if isinstance(val, (np.floating, np.float64, np.float32)):
        return float(val)
    if isinstance(val, np.bool_):
        return bool(val)
    if isinstance(val, np.ndarray):
        return val.tolist()
    if val is np.nan or (isinstance(val, float) and val != val):  # Check for NaN
        return None
    if pd.isna(val):
        return None
    return val

