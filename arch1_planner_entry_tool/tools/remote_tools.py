"""
Remote tools for arch1_planner_entry_tool.
Both postsale and presale are remote API calls — no local agent code.

  ask_postsale_agent  ->  CES deployed NGA agent (ces.googleapis.com)
  ask_presale_agent   ->  MAA stage API (api.edge-stage.homedepot.com)
"""

import os
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

import httpx
import google.auth
import google.auth.transport.requests
from google.adk.tools import ToolContext

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# CES (postsale NGA agent) config
# ---------------------------------------------------------------------------
_CES_PROJECT = os.environ["CES_PROJECT"]
_CES_LOCATION = os.environ["CES_LOCATION"]
_CES_APP_ID = os.environ["CES_APP_ID"]
_CES_DEPLOYMENT_ID = os.environ["CES_DEPLOYMENT_ID"]
_CES_VERSION_ID = os.environ.get("CES_VERSION_ID", "")
_CES_TIMEOUT = float(os.environ.get("CES_TIMEOUT_SECONDS", "30"))

_CES_BASE = f"projects/{_CES_PROJECT}/locations/{_CES_LOCATION}/apps/{_CES_APP_ID}"
_CES_API_BASE = f"https://ces.googleapis.com/v1beta/{_CES_BASE}"

_CES_SESSION_ID_KEY = "_ces_session_id"

# ---------------------------------------------------------------------------
# MAA (presale Magic Apron) config
# ---------------------------------------------------------------------------
_MAA_URL = os.environ["MAA_API_URL"]
_MAA_COOKIE = os.environ["MAA_COOKIE"]
_MAA_MCVIS_ID = os.environ["MAA_MCVIS_ID"]
_MAA_TIMEOUT = float(os.environ.get("MAA_TIMEOUT_SECONDS", "30"))

_MAA_SESSION_ID_KEY = "_maa_session_id"


def _get_access_token() -> str:
    """Get a fresh GCP access token using application default credentials."""
    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    credentials.refresh(google.auth.transport.requests.Request())
    return credentials.token


# ---------------------------------------------------------------------------
# post_sales_retrieval
# ---------------------------------------------------------------------------
async def post_sales_retrieval(
    user_message: str,
    tool_context: ToolContext = None,
) -> str:
    """
    Send a message to the deployed Home Depot postsale NGA agent via the
    CES (Customer Engagement Suite) API and return its text response.

    Use this for: order status, tracking, cancellations, returns, refunds,
    damaged/missing items, store lookups, and any post-purchase service.

    Args:
        user_message: The customer's message or question.
        tool_context: Injected by ADK — used to persist the CES session ID.

    Returns:
        The postsale agent's text response.
    """
    if tool_context is not None:
        sid = tool_context.state.get(_CES_SESSION_ID_KEY)
        if not sid:
            sid = str(uuid.uuid4())[:20]
            tool_context.state[_CES_SESSION_ID_KEY] = sid
    else:
        sid = str(uuid.uuid4())[:20]

    session_resource = f"{_CES_BASE}/sessions/{sid}"
    deployment_resource = f"{_CES_BASE}/deployments/{_CES_DEPLOYMENT_ID}"
    version_resource = (
        f"{_CES_BASE}/versions/{_CES_VERSION_ID}" if _CES_VERSION_ID else ""
    )
    url = f"{_CES_API_BASE}/sessions/{sid}:runSession"

    config = {
        "session": session_resource,
        "deployment": deployment_resource,
    }
    if version_resource:
        config["version"] = version_resource

    payload = {
        "config": config,
        "inputs": [{"text": user_message}],
    }

    logger.info(f"[post_sales_retrieval] session={sid} message={user_message!r}")

    try:
        token = _get_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=_CES_TIMEOUT) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        logger.error("[post_sales_retrieval] Request timed out")
        return "I'm sorry, the service timed out. Please try again."
    except httpx.HTTPStatusError as e:
        logger.error(
            f"[post_sales_retrieval] HTTP {e.response.status_code}: {e.response.text[:300]}"
        )
        return f"I'm sorry, the service returned an error ({e.response.status_code}). Please try again."
    except Exception as e:
        logger.error(f"[post_sales_retrieval] Unexpected error: {e}")
        return "I'm sorry, I couldn't reach the service. Please try again."

    outputs = data.get("outputs", [])
    if outputs and outputs[0].get("text"):
        result = outputs[0]["text"].strip()
        logger.info(f"[post_sales_retrieval] response length={len(result)}")
        return result

    logger.warning(f"[post_sales_retrieval] Unexpected response shape: {data}")
    return "I'm sorry, I didn't receive a valid response. Please try again."


# ---------------------------------------------------------------------------
# magic_apron_retrieval — MAA stage API (identical to arch2)
# ---------------------------------------------------------------------------
async def magic_apron_retrieval(
    user_question: str,
    zip_code: str = "30339",
    store_id: str = "121",
    item_id: Optional[str] = None,
    tool_context: ToolContext = None,
) -> str:
    """
    Call the deployed Magic Apron Assistant API for product discovery,
    buying advice, specs, DIY guidance, and store/availability questions.

    MAA is stateful: reusing the same sessionId maintains BigTable-backed
    conversation history across turns automatically.

    Args:
        user_question: The customer's current question.
        zip_code:      Customer's ZIP code for local availability context.
        store_id:      Home Depot store ID (defaults to "121").
        item_id:       Product item ID — provide only when asking about a specific product.
        tool_context:  Injected by ADK — used to persist the MAA session ID.

    Returns:
        A plain-text answer with optional product recommendations.
    """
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
        f"[magic_apron_retrieval] question={user_question!r} zip={zip_code} store={store_id}"
    )

    try:
        async with httpx.AsyncClient(timeout=_MAA_TIMEOUT) as client:
            response = await client.post(_MAA_URL, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        logger.error("[magic_apron_retrieval] Request timed out")
        return "I'm sorry, the product search service timed out. Please try again."
    except httpx.HTTPStatusError as e:
        logger.error(
            f"[magic_apron_retrieval] HTTP {e.response.status_code}: {e.response.text[:200]}"
        )
        return f"I'm sorry, the product search service returned an error ({e.response.status_code}). Please try again."
    except Exception as e:
        logger.error(f"[magic_apron_retrieval] Unexpected error: {e}")
        return (
            "I'm sorry, I couldn't reach the product search service. Please try again."
        )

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
        if p.get("href"):
            parts.append(f"  Link: {p['href']}")
        return "\n".join(parts)

    related_content = data.get("relatedContent", {})
    best_matches = related_content.get("recommendations", {}).get("bestMatch", [])
    if best_matches:
        lines = [_format_product(p, "★") for p in best_matches[:3]]
        sections.append("**Best match:**\n" + "\n\n".join(lines))

    search_results = related_content.get("relatedSearchResults", [])
    if search_results:
        lines = [_format_product(p) for p in search_results[:5]]
        sections.append("**Related products:**\n" + "\n\n".join(lines))

    suggested_questions = data.get("suggestedQuestions", [])
    if suggested_questions:
        q_lines = "\n".join(f"- {q}" for q in suggested_questions[:4])
        sections.append(f"**Suggested follow-up questions:**\n{q_lines}")

    result = "\n\n".join(sections).strip()
    if not result:
        return "I found some results but couldn't generate a summary. Please try rephrasing your question."

    logger.info(f"[magic_apron_retrieval] answer length={len(result)}")
    return result
