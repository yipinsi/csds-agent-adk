# paint_agent/tools/declarations.py
"""Paint agent tool declarations for Google GenAI function calling."""

from google.genai.types import FunctionDeclaration

# Constants for reusable schema definitions
_COLOR_FAMILIES = [
    "blue", "green", "red", "yellow", "orange", "purple",
    "white", "gray", "brown", "black", "neutral", "popular"
]

_RGB_SCHEMA = {
    "type": "object",
    "description": "RGB estimate based on user's color description",
    "properties": {
        "r": {"type": "integer", "minimum": 0, "maximum": 255},
        "g": {"type": "integer", "minimum": 0, "maximum": 255},
        "b": {"type": "integer", "minimum": 0, "maximum": 255},
    },
    "required": ["r", "g", "b"],
}


def get_paint_color_catalog_declaration() -> FunctionDeclaration:
    """Declaration for the get_paint_color_catalog tool."""
    return FunctionDeclaration(
        name="get_paint_color_catalog",
        description=(
            "Find paint colors by RGB similarity. YOU must estimate RGB values from user's description.\n\n"
            "SINGLE COLOR: One RGB estimate. Example: 'sage green' → [{r:140,g:155,b:120}]\n\n"
            "CHARACTERISTIC/MOOD: Multiple diverse RGBs across color families.\n"
            "Example: 'vibrant' → [{r:255,g:87,b:51}, {r:0,g:191,b:255}, {r:255,g:215,b:0}]\n\n"
            "VARIETY REQUESTS ('other', 'different', 'more options'): Check recommended_colors in state, "
            "note their RGB values, then use RGBs at least 50+ units away in any channel to get fresh results.\n\n"
            "Auto-selects first color for visualization."
        ),
        parameters={
            "type": "object",
            "properties": {
                "estimated_rgbs": {
                    "type": "array",
                    "description": "RGB estimates inferred from user description. Multiple for variety/characteristics.",
                    "items": _RGB_SCHEMA,
                    "minItems": 1,
                    "maxItems": 6,
                },
                "color_family": {
                    "type": "string",
                    "enum": _COLOR_FAMILIES,
                    "description": "Filter by color family. Use 'popular' for trending. Omit for characteristic queries.",
                },
                "k": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "description": "Colors per RGB estimate (default: 1 for multi-RGB, 5 for single-RGB)",
                },
            },
            "required": ["estimated_rgbs"],
        },
    )


def get_set_selected_color_declaration() -> FunctionDeclaration:
    """Declaration for the set_selected_color tool."""
    return FunctionDeclaration(
        name="set_selected_color",
        description=(
            "Sets a specific color as selected for visualization. "
            "CALL when user explicitly names a color (e.g., 'show me Secret Meadow'). "
            "Extract ONLY the color name—remove codes/RGB (e.g., 'Secret Meadow - S360-6' → 'Secret Meadow'). "
            "Call BEFORE visualize_paint_color. "
            "DO NOT call for multiple color recommendations (use get_paint_color_catalog instead)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "color_name": {
                    "type": "string",
                    "description": "Paint color name only (no codes/RGB). E.g., 'Secret Meadow', 'Polar Bear'",
                },
            },
            "required": ["color_name"],
        },
    )


def get_visualize_paint_color_declaration() -> FunctionDeclaration:
    """Declaration for the visualize_paint_color tool."""
    return FunctionDeclaration(
        name="visualize_paint_color",
        description=(
            "Renders the selected paint color on the user's uploaded room photo.\n\n"
            "CALL THIS TOOL when the user wants to SEE a color applied to their room/walls. "
            "Intent signals: visualize, show, apply, display, render, paint my walls, see how it looks, "
            "try it, put it on, preview—in ANY language.\n\n"
            "PREREQUISITES: 1) User has uploaded a room image, 2) A color is selected in state.\n\n"
            "WORKFLOW: set_selected_color(name) → visualize_paint_color()\n\n"
            "IMPORTANT: Call this tool directly. Never output code like 'tool_code' or 'print()'. "
            "If prerequisites missing, ask user to upload image or select a color first.\n\n"
            "ERROR HANDLING: If tool returns 'partial_success', convey the message naturally to user."
        ),
        parameters={
            "type": "object",
            "properties": {
                "paint_colors": {
                    "type": "array",
                    "description": "OPTIONAL: Up to 4 color names. Omit—tool uses state automatically.",
                    "items": {"type": "string"},
                },
            },
            "required": [],
        },
    )


def get_paint_color_products_declaration() -> FunctionDeclaration:
    """Declaration for the get_paint_color_products tool."""
    return FunctionDeclaration(
        name="get_paint_color_products",
        description=(
            "Get paint products (price, brand, size, sheen) for a color. "
            "CALL IMMEDIATELY when user wants to buy/purchase/shop - DO NOT ask for clarification. "
            "'Shop this paint' or 'buy this' → use selected_color_name from state. "
            "Show ALL products if no filters specified. "
            "Examples: 'buy Polar Bear' → paint_color_name='Polar Bear'; "
            "'shop this paint' → paint_color_name=selected_color_name from state"
        ),
        parameters={
            "type": "object",
            "properties": {
                "paint_color_name": {
                    "type": "string",
                    "description": "Paint color name. E.g., 'Antique White', 'Polar Bear'",
                },
                "brand": {
                    "type": "string",
                    "description": "Brand filter. E.g., 'BEHR', 'BEHR ULTRA', 'BEHR MARQUEE'",
                },
                "sheen": {
                    "type": "string",
                    "description": "Sheen filter. E.g., 'satin', 'semi-gloss', 'flat', 'eggshell'",
                },
                "container_size": {
                    "type": "string",
                    "description": "Size filter. E.g., '1 gallon', '1 quart', '5 gallon', 'sample'",
                },
            },
            "required": ["paint_color_name"],
        },
    )


def get_search_homedepot_products_declaration() -> FunctionDeclaration:
    """Declaration for the search_homedepot_products tool."""
    return FunctionDeclaration(
        name="search_homedepot_products",
        description=(
            "Search Home Depot for paint supplies, tools, and accessories (NOT paint colors). "
            "Simplify queries to 2-4 word product terms. "
            "Examples: 'best brushes for walls' → 'interior paint brush'; "
            "'cover floors while painting' → 'drop cloth'; "
            "'I need rollers' → 'paint roller'. "
            "For paint colors, use get_paint_color_catalog or get_paint_color_products."
        ),
        parameters={
            "type": "object",
            "properties": {
                "search_query": {
                    "type": "string",
                    "description": "Simplified 2-4 word product term. E.g., 'paint roller', 'painters tape'",
                },
            },
            "required": ["search_query"],
        },
    )