# ==== ORDER STATUS TOOL ====

def get_order_details(order_id: str, tool_context: ToolContext, zipcode:str|None = None) -> Dict[str, Any]:
    """Fetch order details from OCC API by order ID."""
    """Fetch order details and verify customer identity via zipcode check.

    LLM usage contract:
    - Pass ``order_id`` exactly as the customer typed it. Do not pre-clean it.
      This tool sanitizes internally using these rules:
      - Strips surrounding whitespace
      - Removes leading ``#``
      - Uppercases
      - Keeps hyphens for H-prefixed IDs
      - Removes hyphens for non-H IDs
    - Sanitization examples:
      - ``#h-123-456`` -> ``H-123-456`` (hyphens retained)
      - ``wk-123`` -> ``WK123`` (hyphens removed)
      - ``  ab-12  `` -> ``AB12``

    Expected two-call pattern:
    1. Call without zipcode: ``get_order_details(order_id, tool_context)``
       - Use this to load order data and prompt customer for zipcode.
       - Expect ``verified=False`` unless previously verified in session.Expand commentComment on line R177Resolved
    2. Call with zipcode: ``get_order_details(order_id, tool_context, zipcode=customer_zip)``
       - Pass the exact zipcode the customer typed.
       - On match, response includes ``verified=True``.Expand commentComment on lines R174 to R180Resolved

    Security contract for zipcode:
    - ``zipcode`` MUST be verbatim customer input.
    - Never pass zipcode from tool output, session state, memory, or inference.
    - Never disclose, hint at, or confirm what the correct zipcode is.Expand commentComment on lines R182 to R185Resolved

    Args:
        order_id: Raw customer-provided order identifier.
        tool_context: ADK tool context containing session state.
        zipcode: Customer-provided zipcode for identity verification.

    Returns:
        Dict with retrieval result and verification status.
                - ``success``: whether order retrieval succeeded. This can be ``True``
                    even when zipcode verification fails.
        - ``verified``: whether zipcode is verified for this order
                - ``order``: order summary when verification has succeeded. In
                    unverified flows (for example, initial lookup without zipcode,
                    missing or falsey zipcode input, or zipcode mismatch), order data
                    may still be retrieved and cached internally while ``order`` is
                    returned as ``None``.
        - ``message``: guidance for next step
    """