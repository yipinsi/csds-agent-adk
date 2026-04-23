import logging
import json
from typing import Dict, List, Any, Iterable, Tuple

logger = logging.getLogger(__name__)

# ---------- tiny, fast helpers ----------

_MISSING = {None, ""}


def _is_missing(v: Any) -> bool:
    if isinstance(v, (dict, list)):
        return False
    return v in _MISSING



def _escape_md(v: Any) -> str:
    if v is None:
        return ""
    return str(v).replace("|", r"\|")


def _drop_sparse_columns(rows: List[Dict[str, Any]], keep_ratio: float = 0.10) -> List[str]:
    """Keep columns present with non-missing values in >= keep_ratio of rows."""
    if not rows:
        return []
    total = len(rows)
    min_non_missing = max(1, int(total * keep_ratio))
    # union of keys
    cols = set()
    for r in rows:
        cols.update(r.keys())
    keep_cols = []
    for c in cols:
        cnt = 0
        for r in rows:
            if c in r and not _is_missing(r.get(c)):
                cnt += 1
        if cnt >= min_non_missing:
            keep_cols.append(c)
    return keep_cols


def _ordered_columns(rows: List[Dict[str, Any]], keep_cols: Iterable[str], max_cols: int = None) -> List[str]:
    """Prefer first-row key order, then remaining keep_cols."""
    keep_cols = list(keep_cols)
    if not rows:
        return keep_cols[:max_cols] if max_cols else keep_cols
    seen = set()
    ordered = []
    for k in rows[0].keys():
        if k in keep_cols and k not in seen:
            seen.add(k)
            ordered.append(k)
    for k in keep_cols:
        if k not in seen:
            ordered.append(k)
    return ordered[:max_cols] if max_cols else ordered


def _markdown_table(rows: List[Dict[str, Any]], cols: List[str], max_rows: int = None) -> str:
    if not rows or not cols:
        return ""
    out = []
    header = "| " + " | ".join(_escape_md(c) for c in cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    out.append(header)
    out.append(sep)

    rows_to_process = rows[:max_rows] if max_rows else rows
    for r in rows_to_process:
        out.append("| " + " | ".join(_escape_md(r.get(c, "")) for c in cols) + " |")

    return "\n".join(out) + "\n"


def _wrap_md(table_md: str, title: str | None) -> str:
    return table_md

# ---------- drop-in replacements ----------

async def format_rec_catalog(
        recs_catalog: Dict[str, List[Dict[str, Any]]],
        max_rows: int = None,
        max_cols: int = None
) -> str:
    """
    Format recommendations catalog as markdown table.

    Args:
        recs_catalog: Dictionary with category as key and list of product dicts as value
        max_rows: Maximum number of rows to include (None for no limit)
        max_cols: Maximum number of columns to include (None for no limit)

    recs_catalog: { <category>: [ {id:..., name:..., ...}, ... ], ... }
    Returns GitHub-style markdown (≤48 rows × 20 columns).

    Returns:
        Markdown formatted table string
    """
    # Flatten to list[dict] and add category
    try:
        rows: List[Dict[str, Any]] = []
        for category, products in (recs_catalog or {}).items():
            if not products:
                continue
            for p in products:
                # shallow copy; add/overwrite fields safely
                r = dict(p) if isinstance(p, dict) else {"value": p}
                r["category"] = category
                # skip product if no price info, as downstream product grounding process will filter it out and may cause empty product cards
                if "price" in r and r.get("price") in (None, ""):
                    continue
                rows.append(r)

        if not rows:
            return _wrap_md("", "Product Recommendations Data")

        # Rename id -> product_id (if present)
        for r in rows:
            if "id" in r and "product_id" not in r:
                r["product_id"] = r.pop("id")

        # Drop sparse columns (>=90% missing); ensure 'category' stays if present
        keep_cols = _drop_sparse_columns(rows, keep_ratio=0.10)
        if "category" in rows[0] and "category" not in keep_cols:
            keep_cols.append("category")

        # Order columns (first row order → rest), cap to max_cols, for example cap width to 20
        cols = _ordered_columns(rows, keep_cols, max_cols=max_cols)

        # Build markdown table, cap to max_rows, for example 48 rows
        table_md = _markdown_table(rows, cols, max_rows=max_rows)

        # Wrap with markers and title
        return _wrap_md(table_md, "Recommendations Product Data")
    except Exception as e:
        logger.error(f"Error in format_rec_catalog: {str(e)}")
        return ""


def dataframe_to_markdown_fast(rows: List[Dict[str, Any]], title: str | None = None,
                               max_rows: int = None,
                               max_cols: int = None
                               ) -> str:
    try:
        keep_cols = _drop_sparse_columns(rows, keep_ratio=0.10)
        cols = _ordered_columns(rows, keep_cols, max_cols=max_cols)
        table_md = _markdown_table(rows, cols, max_rows=max_rows)
        return _wrap_md(table_md, title)
    except Exception as e:
        logger.error(f"Error in dataframe_to_markdown_fast: {str(e)}")
        return ""


def _kv_rows(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Convert a dict of primitive values into table rows: [{key, value}, ...].
    Non-primitive values are converted to compact JSON strings.
    """
    rows = []
    for k, v in d.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            val = "" if _is_missing(v) else v
        else:
            # Compact representation for nested values
            try:
                val = json.dumps(v, separators=(",", ":"))
            except Exception:
                val = str(v)
        rows.append({"key": k, "value": val})
    return rows


def _is_list_of_dicts(lst: List[Any]) -> bool:
    return bool(lst) and all(isinstance(x, dict) for x in lst)


def _render_list_md(name: str, lst: List[Any], max_rows: int = None, max_cols: int = None) -> str:
    """
    Render a list either as a table (if list of dicts) or a bullet list (for primitives).
    """
    out = []
    out.append(f"## {_escape_md(name)}")

    if not lst:
        out.append("- *(empty list)*")
        return "\n".join(out) + "\n"

    if _is_list_of_dicts(lst):
        # Table rendering with your column filtering/order helpers
        keep_cols = _drop_sparse_columns(lst, keep_ratio=0.10)
        cols = _ordered_columns(lst, keep_cols, max_cols=max_cols)
        table_md = _markdown_table(lst, cols, max_rows=max_rows)
        out.append(table_md)
    else:
        # Bullet list for primitives/mixed
        for i, item in enumerate(lst[:max_rows] if max_rows else lst):
            if isinstance(item, (dict, list)):
                # Compact JSON for nested items to avoid deep recursion in list-of-mixed
                try:
                    item_str = json.dumps(item, separators=(",", ":"))
                except Exception:
                    item_str = str(item)
                out.append(f"- `{_escape_md(item_str)}`")
            else:
                out.append(f"- `{_escape_md(item)}`")
        out.append("")  # trailing newline

    return "\n".join(out)


def json_response_to_markdown(
    data: Dict[str, Any],
    title: str = "JSON Response",
    max_rows: int = None,
    max_cols: int = None
) -> str:
    """
    Render a JSON/dict into Markdown using your fast helpers.

    Strategy:
      - Top-level primitives → one key–value table
      - Top-level dicts → each rendered as a subsection & table
      - Top-level lists:
          * list of dicts → table
          * list of primitives → bullet list

    Args:
        data: JSON as a Python dict.
        title: Optional top-level title.
        max_rows: Cap rows in generated tables/lists.
        max_cols: Cap columns in generated tables of dicts.

    Returns:
        Markdown string.
    """
    try:
        if not isinstance(data, dict):
            # Coerce non-dict into a minimal representation
            try:
                payload = {"value": json.dumps(data, separators=(",", ":"))}
            except Exception:
                payload = {"value": str(data)}
            rows = _kv_rows(payload)
            md = _markdown_table(rows, ["key", "value"], max_rows=max_rows)
            return _wrap_md(f"# {title}\n\n{md}", title)

        sections = []
        # Gather primitives at top-level into a small KV table
        primitives: Dict[str, Any] = {}
        complex_items: List[Tuple[str, Any]] = []

        for k, v in data.items():
            if isinstance(v, (str, int, float, bool)) or v is None:
                primitives[k] = v
            else:
                complex_items.append((k, v))

        # Title
        header = f"# {_escape_md(title)}\n"

        # Top-level KV table (primitives)
        if primitives:
            rows = _kv_rows(primitives)
            table_md = _markdown_table(rows, ["key", "value"], max_rows=max_rows)
            sections.append(table_md)

        # Render complex items: dicts → sub-tables, lists → table or bullets
        for name, value in complex_items:
            if isinstance(value, dict):
                # Render dict as subsection with KV rows; nested dict values are compact JSON
                rows = _kv_rows(value)
                keep_cols = _drop_sparse_columns(rows, keep_ratio=0.10)
                cols = _ordered_columns(rows, keep_cols, max_cols=max_cols)
                table_md = _markdown_table(rows, cols or ["key", "value"], max_rows=max_rows)
                sections.append(f"## {_escape_md(name)}\n{table_md}")
            elif isinstance(value, list):
                sections.append(_render_list_md(name, value, max_rows=max_rows, max_cols=max_cols))
            else:
                # Fallback primitive (shouldn't hit since captured above)
                sections.append(f"## {_escape_md(name)}\n- `{_escape_md(value)}`\n")

        body = "\n".join(sections).strip() + "\n"
        return _wrap_md(f"{header}\n{body}", title)
    except Exception as e:
        logger.error(f"Error in json_response_to_markdown: {str(e)}")
        return ""