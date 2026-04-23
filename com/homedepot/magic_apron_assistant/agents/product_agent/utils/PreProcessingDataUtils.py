import copy
import re
import logging

from com.homedepot.magic_apron_assistant.agents.product_agent.utils.HomeServicesUtils import HomeServicesUtils
from com.homedepot.magic_apron_assistant.agents.product_agent.utils.ProjectGuideUtils import ProjectGuideUtils

logger = logging.getLogger(__name__)

def strip_html(text: str) -> str:
    if not isinstance(text, str):
        return text
    # remove tags
    text = re.sub(r"<[^>]+>", "", text)
    # collapse whitespace
    return re.sub(r"\s+", " ", text).strip()

def strip_phone_numbers(text: str) -> str:
    """
    Remove phone numbers in various formats from text.
    Handles patterns like: 1-800-XXX-XXXX, 1-855-XXX-XXXX, (800) XXX-XXXX, etc.
    Also removes text like "Call 1-800-XXX-XXXX" or "Please call 1-855-XXX-XXXX".

    Args:
        text (str): Text that may contain phone numbers

    Returns:
        str: Text with phone numbers and surrounding call instructions removed
    """
    if not isinstance(text, str):
        return text

    # Pattern to match various phone number formats with optional "Call" prefix
    # Matches: Call 1-800-555-1234, Please call 1-855-555-1234, 1-800-555-1234, (800) 555-1234, etc.
    patterns = [
        r'(?i)(?:please\s+)?call\s+1[-.]?\d{3}[-.]?\d{3}[-.]?\d{4}',  # Call/Please call 1-800-555-1234
        r'(?i)(?:please\s+)?call\s+\(\d{3}\)\s*\d{3}[-.]?\d{4}',  # Call/Please call (800) 555-1234
        r'(?i)contact\s+us\s+at\s+1[-.]?\d{3}[-.]?\d{3}[-.]?\d{4}',  # Contact us at 1-800-555-1234
        r'1[-.]?\d{3}[-.]?\d{3}[-.]?\d{4}',  # 1-800-555-1234 (standalone)
        r'\(\d{3}\)\s*\d{3}[-.]?\d{4}',  # (800) 555-1234 (standalone)
    ]

    for pattern in patterns:
        text = re.sub(pattern, '', text)

    # Clean up any extra whitespace or punctuation left behind
    text = re.sub(r'\s+', ' ', text)  # Collapse multiple spaces
    text = re.sub(r'\s+([.,;:])', r'\1', text)  # Remove space before punctuation
    text = re.sub(r'^[\s,;.:-]+|[\s,;.:-]+$', '', text)  # Trim leading/trailing punctuation

    return text.strip()

def to_kv(spec_list):
    """Convert [{'specName':..., 'specValue':...}, ...] -> {name:value}"""
    kv = {}
    for s in spec_list or []:
        name = s.get("specName")
        val = s.get("specValue")
        if name is not None:
            kv[name] = val
    return kv

def flatten_key_features(kpf):
    """Extract [{name,value}, ...] from keyProductFeatures"""
    out = []
    if not kpf:
        return out
    items = kpf.get("keyProductFeaturesItems") or []
    for item in items:
        for f in item.get("features", []) or []:
            out.append({"name": f.get("name"), "value": f.get("value")})
    return out

def size_and_fit(sfd):
    """Simplify sizeAndFitDetail.attributeGroups into {label: value}"""
    out = {}
    if not sfd:
        return out
    for grp in sfd.get("attributeGroups", []) or []:
        label = grp.get("dimensionLabel")
        dims = grp.get("attributes", [])
        if dims:
            # If there are multiple, join with ' x '
            val = " x ".join([str(d.get("dimensions")) for d in dims if d.get("dimensions") is not None])
            if label:
                out[label] = val
    return out

def collect_bullets(descriptive_attrs, keep_html=False, extract_service_links=False):
    bullets = []
    rich = []
    service_links = []

    for d in descriptive_attrs or []:
        name = d.get("name", "")
        val = d.get("value")
        if not isinstance(val, str):
            continue
        if name.lower().startswith("bullet"):
            # Extract service URLs from this bullet only if extract_service_links is True
            if extract_service_links:
                urls = extract_service_urls_from_html(val)
                if urls:
                    service_links.extend(urls)
                # Strip service URL anchor tags from the HTML to avoid conflicts
                # The URLs are now in service_links_from_bullets and installation_services
                val = strip_service_links_from_html(val)
                try:
                    # Also strip phone numbers from home services content
                    val = strip_phone_numbers(val)
                except:
                    logger.warning("Error parsing out installation services 1800 phonenumber")

            if keep_html:
                rich.append(val)
                bullets.append(strip_html(val))
            else:
                bullets.append(strip_html(val))

    result = {"bullets": bullets}
    if keep_html:
        result["bullets_html"] = rich
    if service_links:
        result["service_links_from_bullets"] = service_links

    return result

def info_guides(resources):
    out = []
    for doc in (resources or {}).get("infoAndGuides", []) or []:
        out.append({"name": doc.get("name"), "url": doc.get("url")})
    return out

def specification_groups_to_dict(spec_groups):
    """Turn array of groups into {title: {name:value}}"""
    out = {}
    for grp in spec_groups or []:
        title = grp.get("specTitle") or "Misc"
        out[title] = to_kv(grp.get("specifications") or [])
    return out

def remove_nulls(obj):
    """Recursively drop keys with None values and empty containers."""
    if isinstance(obj, dict):
        cleaned = {k: remove_nulls(v) for k, v in obj.items() if v is not None}
        # drop empty dicts/lists
        return {k: v for k, v in cleaned.items() if not (isinstance(v, (dict, list)) and len(v) == 0)}
    if isinstance(obj, list):
        cleaned = [remove_nulls(v) for v in obj if v is not None]
        return [v for v in cleaned if not (isinstance(v, (dict, list)) and len(v) == 0)]
    return obj

async def organize_product(product_info_api_result: dict, drop_nulls: bool = False, keep_html_in_bullets: bool = False, include_raw: bool = False, home_services: bool = False) -> dict:
    src = product_info_api_result.get("data", {}).get("product", {})
    if not src:
        return {"product": {"message": "ItemId not found"}}

    out = {
        "product": {
            "identifiers": {
                "skuClassification": src.get("identifiers", {}).get("skuClassification"),
                "productType":       src.get("identifiers", {}).get("productType"),
                "storeSkuNumber":    src.get("identifiers", {}).get("storeSkuNumber"),
                "brandName":         src.get("identifiers", {}).get("brandName"),
                "modelNumber":       src.get("identifiers", {}).get("modelNumber"),
                "itemId":            src.get("identifiers", {}).get("itemId") or src.get("itemId"),
                "parentId":          src.get("identifiers", {}).get("parentId"),
                "isSuperSku":        src.get("identifiers", {}).get("isSuperSku"),
                "canonicalUrl":      src.get("identifiers", {}).get("canonicalUrl"),
                "specialOrderSku":   src.get("identifiers", {}).get("specialOrderSku"),
                "upc":               src.get("identifiers", {}).get("upc"),
                "upcGtin13":         src.get("identifiers", {}).get("upcGtin13"),
                "roomVOEnabled":     src.get("identifiers", {}).get("roomVOEnabled"),
            },
            "availability": {
                "type":         (src.get("availabilityType") or {}).get("type"),
                "discontinued": (src.get("availabilityType") or {}).get("discontinued"),
                "status":       (src.get("availabilityType") or {}).get("status"),
                "buyable":      (src.get("availabilityType") or {}).get("buyable"),
            },
            "pricing": {
                # fix if key present with value None
                "price": (src.get("pricing") or {}).get("value"),
                "unitOfMeasure": (src.get("pricing") or {}).get("unitOfMeasure"),
                "alternatePriceDisplay": (src.get("pricing") or {}).get("alternatePriceDisplay"),
                "alternate": (src.get("pricing") or {}).get("alternate"),
                "original": (src.get("pricing") or {}).get("original"),
                "promotion": (src.get("pricing") or {}).get("promotion"),
                "specialBuy": (src.get("pricing") or {}).get("specialBuy"),
                "conditionalPromotions": (src.get("pricing") or {}).get("conditionalPromotions", []),
            },
            "reviews": {
                "totalReviews": _to_int((src.get("reviews") or {}).get("ratingsReviews", {}).get("totalReviews")),
                "averageRating": _to_float((src.get("reviews") or {}).get("ratingsReviews", {}).get("averageRating")),
            },
            "details": {
                "title": src.get("identifiers", {}).get("productLabel"),
                "description": (src.get("details") or {}).get("description"),
                "highlights": (src.get("details") or {}).get("highlights", []),
                **collect_bullets(
                    (src.get("details") or {}).get("descriptiveAttributes"),
                    keep_html=keep_html_in_bullets,
                    extract_service_links=home_services
                ),
                "resources": {
                    "infoAndGuides": info_guides((src.get("details") or {}).get("additionalResources")),
                },
                "collection": (src.get("details") or {}).get("collection"),
            },
            "installation_services": src.get("details", {}).get("installation"),
            "specifications": specification_groups_to_dict(src.get("specificationGroup")),
            "keyFeatures": flatten_key_features(src.get("keyProductFeatures")),
            "sizeAndFit": size_and_fit(src.get("sizeAndFitDetail")),
            "meta": {
                "badges": src.get("badges", []),
                "favoriteCount": (src.get("favoriteDetail") or {}).get("count"),
                "dataSource": src.get("dataSource") or product_info_api_result.get("data", {}).get("dataSource"),
                "dataSources": src.get("dataSources"),
                "seoDescription": src.get("seoDescription"),
                "subscription": src.get("subscription"),
            }
        }
    }
    if home_services:
        service_program_category = ((out.get("product") or {}).get("installation_services") or {}).get("programCategory", None)
        if service_program_category:
            home_services_product_addition =  await HomeServicesUtils.enrich_product_with_home_services(
                out["product"],
                service_program_category
            )
            out["product"] = home_services_product_addition
        else:
            # default when no program category found, so the LLM knows no services are available
            out["product"]["installation_services"] = {"home_service_url_info":{ "service_url": "NotAvailable" }}
    if include_raw:
        out["_raw"] = copy.deepcopy(product_info_api_result)  # keep a full copy if you want every original bit preserved

    if drop_nulls:
        out = remove_nulls(out)
    return out


def _to_int(x):
    try:
        return int(x)
    except Exception:
        return x

def _to_float(x):
    try:
        return float(x)
    except Exception:
        return x


async def get_PIP_product_guide_details(model_name, guide_input):
        """
        Generates project guide details using the new utility that checks PDF first,
        then falls back to Google search retrieval without LLM calls.

        Args:
            model_name (str): The name of the model to use (e.g., "flash002").
            guide_input (dict): The user question for project guide intent and the product oms_id.
        Returns:
            str: Response from the utility.
        """

        try:
            # Use the new utility that checks PDF first, then falls back to Google search

            response_text = await ProjectGuideUtils.get_project_guide_details(
                oms_id=guide_input["oms_id"],
                question=guide_input["user_question"]
            )
            
            return response_text

        except Exception as e:
            logger.error(f"Error generating PIP project guide: {str(e)}")
            return f"An error occurred while retrieving the project guide: {str(e)}"


def extract_service_urls_from_html(html_text: str) -> list:
    """
    Extract Home Depot service URLs from HTML text and append vfrom=magicapron parameter.

    Args:
        html_text (str): HTML text containing anchor tags with service URLs

    Returns:
        list: List of dicts with 'url' and 'title' keys, with vfrom=magicapron appended
    """
    # Validate input: must be non-empty string
    if not isinstance(html_text, str) or not html_text.strip():
        return []

    service_urls = []

    try:
        # Pattern to match anchor tags with homedepot.com/services URLs
        pattern = r'<a[^>]+href=["\']([^"\']*homedepot\.com/services[^"\']*)["\'][^>]*>([^<]*)</a>'
        matches = re.findall(pattern, html_text, re.IGNORECASE)

        if not matches:
            return []

        for url, title in matches:
            try:
                # Clean up the URL (remove HTML entities like &nbsp;)
                clean_url = url.strip()
                clean_title = title.strip() or "Home Services"

                # Add vfrom=magicapron parameter if not already present
                if 'vfrom=' not in clean_url:
                    separator = '&' if '?' in clean_url else '?'
                    clean_url = f"{clean_url}{separator}vfrom=magicapron"

                service_urls.append({
                    "url": clean_url,
                    "title": clean_title
                })

            except Exception as e:
                # Skip individual URL processing errors
                continue

    except (re.error, Exception) as e:
        # Handle regex errors and any other unexpected errors
        logger.error(f"extract_service_urls_from_html: error during URL extraction: {str(e)}", exc_info=False)
        return []
    return service_urls


def strip_service_links_from_html(html_text: str) -> str:
    """
    Remove service URL anchor tags from HTML text while preserving the link text.
    This ensures the LLM doesn't extract URLs from bullets_html when structured fields exist.

    Args:
        html_text (str): HTML text that may contain service URL anchor tags

    Returns:
        str: HTML text with anchor tags removed but text preserved
    """
    if not isinstance(html_text, str) or not html_text.strip():
        return html_text

    try:
        # Pattern to find service link anchor tags
        # This will match: <a href="...homedepot.com/services...">link text</a>
        # And replace with just: link text
        pattern = r'<a[^>]+href=["\'][^"\']*homedepot\.com/services[^"\']*["\'][^>]*>([^<]*)</a>'
        cleaned_html = re.sub(pattern, r'\1', html_text, flags=re.IGNORECASE)

        return cleaned_html

    except Exception as e:
        logger.error(f"strip_service_links_from_html: error processing HTML: {str(e)}", exc_info=False)
        return html_text

