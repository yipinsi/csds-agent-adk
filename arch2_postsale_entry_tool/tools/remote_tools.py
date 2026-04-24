"""
Remote tool for arch2_postsale_entry_tool.
Calls the deployed Magic Apron Assistant (MAA) retrieval-details API.
"""

import os
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx
from google.adk.tools import ToolContext

logger = logging.getLogger(__name__)

_MAA_URL = os.environ.get(
    "MAA_API_URL",
    "https://api.edge-stage.homedepot.com/magic-apron-assistant/retrieval-details",
)
_MAA_COOKIE = os.environ.get("MAA_COOKIE", "x-maa-ttsearch=TokenOptTest")
_MAA_MCVIS_ID = os.environ.get("MAA_MCVIS_ID", "9876543212345678911000")
_MAA_TIMEOUT = float(os.environ.get("MAA_TIMEOUT_SECONDS", "30"))
# State key used to persist the MAA session ID for the lifetime of the ADK session
_MAA_SESSION_ID_KEY = "_maa_session_id"


async def ask_presale_agent(
    user_question: str,
    zip_code: str = "30339",
    store_id: str = "121",
    item_id: Optional[str] = None,
    tool_context: ToolContext = None,
) -> str:
    """
    Call the deployed Magic Apron Assistant API for product discovery,
    buying advice, specs, DIY guidance, and store/availability questions.

    MAA is stateful: it stores conversation history in BigTable keyed by
    sessionId. We reuse the same sessionId for the entire ADK session so
    MAA has full multi-turn context without needing to repeat prior info
    in user_question.

    Args:
        user_question: The customer's current question.
        zip_code:      Customer's ZIP code for local availability context.
        store_id:      Home Depot store ID (defaults to "121").
        item_id:       Product item ID — provide only when asking about a specific product.
        tool_context:  Injected by ADK — used to persist the MAA session ID.

    Returns:
        A plain-text answer from the Magic Apron Assistant, optionally followed
        by a short list of recommended products with prices.
    """
    # Reuse the same MAA session ID for the lifetime of this ADK session
    # so BigTable-backed conversation history is maintained across turns.
    if tool_context is not None:
        sid = tool_context.state.get(_MAA_SESSION_ID_KEY)
        if not sid:
            sid = str(uuid.uuid4())
            tool_context.state[_MAA_SESSION_ID_KEY] = sid
    else:
        sid = str(uuid.uuid4())
    page_type = "PIP" if item_id else "PLP"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    payload = {
        "userContext": {
            "userIdentities": {"mcvisId": _MAA_MCVIS_ID, "svocId": None},
            "sessionId": sid,
            "storeId": store_id,
            "zipCode": zip_code,
            "deviceType": "desktop",
            "language": "en-US",
        },
        "pageContext": {
            "pageType": page_type,
            "referrerPage": page_type,
            "timestamp": timestamp,
        },
        "questionContext": {
            "userQuestion": user_question[:250],
            "itemId": item_id,
            "recentSearchTerms": [],
        },
        "suggestedQuestions": False,
        "followUpQuestions": False,
    }

    headers = {
        "Content-Type": "application/json",
        "Cookie": _MAA_COOKIE,
    }

    logger.info(
        f"[ask_presale_agent] question={user_question!r} zip={zip_code} store={store_id} item={item_id}"
    )

    try:
        async with httpx.AsyncClient(timeout=_MAA_TIMEOUT) as client:
            response = await client.post(_MAA_URL, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        logger.error("[ask_presale_agent] Request timed out")
        return "I'm sorry, the product search service timed out. Please try again."
    except httpx.HTTPStatusError as e:
        logger.error(
            f"[ask_presale_agent] HTTP {e.response.status_code}: {e.response.text[:200]}"
        )
        return f"I'm sorry, the product search service returned an error ({e.response.status_code}). Please try again."
    except Exception as e:
        logger.error(f"[ask_presale_agent] Unexpected error: {e}")
        return (
            "I'm sorry, I couldn't reach the product search service. Please try again."
        )

    # --- Parse response ---
    summary = data.get("responseSummary", {}).get("summaryAnswer", "").strip()
    sections: list[str] = [summary] if summary else []

    def _format_product(p: dict, label: str = "•") -> str:
        parts = [f"{label} **{p.get('description', 'Unknown product')}**"]
        if p.get("brandName"):
            parts.append(f"  Brand: {p['brandName']}")
        if p.get("itemId"):
            parts.append(f"  Item #: {p['itemId']}")
        if p.get("price") is not None:
            parts.append(f"  Price: ${p['price']:,.2f}")
        if p.get("averageRating") is not None:
            reviews = p.get("totalReviews", "")
            reviews_str = f" ({int(float(reviews)):,} reviews)" if reviews else ""
            parts.append(f"  Rating: {float(p['averageRating']):.1f}★{reviews_str}")
        if p.get("category"):
            parts.append(f"  Category: {' > '.join(p['category'])}")
        if p.get("href"):
            parts.append(f"  Link: {p['href']}")
        return "\n".join(parts)

    related_content = data.get("relatedContent", {})

    # Best match products (highest priority)
    best_matches = related_content.get("recommendations", {}).get("bestMatch", [])
    if best_matches:
        lines = [_format_product(p, "★") for p in best_matches[:3]]
        sections.append("**Best match:**\n" + "\n\n".join(lines))

    # Related search results
    search_results = related_content.get("relatedSearchResults", [])
    if search_results:
        lines = [_format_product(p) for p in search_results[:5]]
        sections.append("**Related products:**\n" + "\n\n".join(lines))

    # Suggested follow-up questions (helps the LLM continue the conversation)
    suggested_questions = data.get("suggestedQuestions", [])
    if suggested_questions:
        q_lines = "\n".join(f"- {q}" for q in suggested_questions[:4])
        sections.append(f"**Suggested follow-up questions:**\n{q_lines}")

    # Follow-up questions from MAA
    follow_up_questions = data.get("followUpQuestions", [])
    if follow_up_questions:
        fq_lines = "\n".join(f"- {q}" for q in follow_up_questions[:4])
        sections.append(f"**Follow-up questions:**\n{fq_lines}")

    result = "\n\n".join(sections).strip()

    if not result:
        logger.warning("[ask_presale_agent] Empty response from MAA")
        return "I found some results but couldn't generate a summary. Please try rephrasing your question."

    logger.info(f"[ask_presale_agent] answer length={len(result)}")
    return result
