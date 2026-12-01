import re
from statistics import median
from typing import Optional

from rapidfuzz import fuzz

from app.schemas.pdf_schemas import LineItem
from app.services.direct.models import WordToken
from app.services.direct.normalize import clean_vehicle, parse_amount

_HEADER_SYNONYMS: dict[str, tuple[str, ...]] = {
    "serial": ("sr", "srno", "sr no", "sno", "sl", "sl no", "s.no"),
    "description": (
        "description",
        "particulars",
        "item",
        "goods",
        "product",
        "service",
        "material",
        "commodity",
    ),
    "hsn": ("hsn", "sac", "hsn/sac", "hsn code"),
    "qty": ("qty", "quantity", "nos", "pcs", "units", "weight"),
    "unit": ("unit", "uom", "per"),
    "rate": ("rate", "price", "unit price", "mrp", "rate/mt"),
    "gst_pct": ("gst", "gst%", "gst %", "tax %"),
    "amount": ("amount", "total", "value", "net amt", "taxable", "taxable value"),
    "vehicle": ("truck no", "vehicle no", "lorry no", "truck"),
    "cgst": ("cgst",),
    "sgst": ("sgst", "sgst/utgst"),
    "igst": ("igst",),
}

_TAX_ROW_RE = re.compile(
    r"\b(?:CGST|SGST|UTGST|IGST|CESS|COMPENSAT\w*|TCS|ROUND\s*OFF|OUTPUT\s*TAX|CENTRAL\s*TAX|STATE(?:/UT)?\s*TAX|TAX\s*COLLECTED\s*AT\s*SOURCE)\b",
    re.IGNORECASE,
)

_TABLE_STOP_RE = re.compile(
    r"\b(?:sub\s*total|subtotal|grand\s*total|gross\s*value|total\s*amount|net\s*amount|total\s*invoice|total\s*gst|bill\s*amount|amount\s*in\s*words|amount\s*chargeable|tax\s*amount\s*\(in\s*words\)|bank\s*(?:details|name|a/c)|ifsc|declaration|terms\s*&?\s*condition|subject\s*to|computer\s*generated|authori[sz]ed|e[\s-]*way\s*bill|eway\s*bill|irn\s*no|ack\s*no)\b",
    re.IGNORECASE,
)

_SUBHEADER_RE = re.compile(
    r"^(?:code|of|goods|no|\(m\.?t\.?\)|\(per|mts\)|\(amt\)|%|amt|rate|amount|value|tax)+$",
    re.IGNORECASE,
)


def group_tokens_into_lines(tokens: list[WordToken]) -> list[list[WordToken]]:
    """Cluster word tokens into visual horizontal lines per page, sorted top-to-bottom, left-to-right."""
    if not tokens:
        return []

    heights = [max(1.0, t.y1 - t.y0) for t in tokens]
    y_tol = max(3.0, 0.55 * median(heights))

    lines: list[list[WordToken]] = []
    pages = sorted({t.page for t in tokens})

    for page in pages:
        page_tokens = sorted(
            (t for t in tokens if t.page == page),
            key=lambda t: ((t.y0 + t.y1) / 2.0, t.x0),
        )
        current_line: list[WordToken] = []
        current_y: Optional[float] = None

        for tok in page_tokens:
            cy = (tok.y0 + tok.y1) / 2.0
            if current_y is None or abs(cy - current_y) <= y_tol:
                current_line.append(tok)
                current_y = sum((t.y0 + t.y1) / 2.0 for t in current_line) / len(current_line)
            else:
                lines.append(sorted(current_line, key=lambda t: t.x0))
                current_line = [tok]
                current_y = cy

        if current_line:
            lines.append(sorted(current_line, key=lambda t: t.x0))

    return lines


def _match_header_col(token_text: str) -> Optional[str]:
    norm = re.sub(r"[^a-z/% .]", "", token_text.lower()).strip().rstrip(".")
    if not norm or len(norm) < 2:
        return None
    for col, keywords in _HEADER_SYNONYMS.items():
        if norm in keywords:
            return col
        for kw in keywords:
            if len(norm) >= 5 and len(kw) >= 5 and fuzz.ratio(norm, kw) >= 85:
                return col
    return None


def _detect_table_columns(line: list[WordToken]) -> Optional[dict[str, float]]:
    """Return mapping of column_name -> x_center if a line looks like an items table header."""
    cols: dict[str, float] = {}
    for i, tok in enumerate(line):
        col = _match_header_col(tok.text)
        if not col and i + 1 < len(line):
            bigram = f"{tok.text} {line[i + 1].text}"
            col = _match_header_col(bigram)
            if col and col not in cols:
                cols[col] = (tok.x0 + line[i + 1].x1) / 2.0
                continue
        if col and col not in cols:
            cols[col] = (tok.x0 + tok.x1) / 2.0

    # Reject Tax/HSN summary tables (they have cgst/sgst but no qty/description)
    if ("cgst" in cols or "sgst" in cols) and "qty" not in cols and "description" not in cols:
        return None

    has_numeric_cols = ("qty" in cols or "rate" in cols) and ("amount" in cols or "description" in cols)
    if len(cols) >= 3 or has_numeric_cols:
        return cols
    return None


def _assign_token_to_column(tok: WordToken, col_centers: dict[str, float]) -> str:
    cx = (tok.x0 + tok.x1) / 2.0
    return min(col_centers.keys(), key=lambda c: abs(cx - col_centers[c]))


def _parse_tax_row_info(
    line_str: str,
) -> Optional[tuple[str, Optional[float], Optional[str], Optional[float]]]:
    """Identify if a row inside the table is a tax/adjustment row."""
    upper = line_str.upper()
    if "ROUND" in upper and "OFF" in upper:
        nums = re.findall(r"[-+]?\d[\d,]*\.\d+|[-+]?\d[\d,]*", line_str)
        amt = parse_amount(nums[-1]) if nums else None
        return ("round_off", None, None, amt)

    if "CGST" in upper or "CENTRAL TAX" in upper:
        key = "cgst"
    elif "SGST" in upper or "UTGST" in upper or "STATE/UT" in upper or "STATE TAX" in upper:
        key = "sgst"
    elif "IGST" in upper or "INTEGRATED" in upper:
        key = "igst"
    elif "CESS" in upper or "COMPENSAT" in upper:
        key = "cess"
    elif "TCS" in upper or "TAX COLLECTED" in upper:
        key = "tcs"
    else:
        return None

    # Ignore percentage numbers when finding the trailing amount
    no_pct = re.sub(r"\d+(?:\.\d+)?\s*%", "", line_str)
    nums = re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", no_pct)
    amt = parse_amount(nums[-1]) if nums else None

    rate_str: Optional[str] = None
    rate_float: Optional[float] = None
    cess_unit_m = re.search(r"(\d+(?:\.\d+)?\s*/\s*[A-Z]+)", line_str, re.IGNORECASE)
    if key == "cess" and cess_unit_m:
        rate_str = re.sub(r"\s+", "", cess_unit_m.group(1)).upper()
    else:
        pct_m = re.search(r"(\d+(?:\.\d+)?)\s*%", line_str)
        if pct_m:
            rate_float = parse_amount(pct_m.group(1))
            if key == "cess":
                rate_str = f"{pct_m.group(1)}%"

    return (key, rate_float, rate_str, amt)


def extract_items_and_tax_rows(
    lines: list[list[WordToken]],
) -> tuple[list[LineItem], dict[str, tuple[Optional[float], Optional[str], Optional[float]]], Optional[str]]:
    """Extract line items from word coordinates across all pages."""
    items: list[LineItem] = []
    table_taxes: dict[str, tuple[Optional[float], Optional[str], Optional[float]]] = {}
    table_vehicle: Optional[str] = None
    col_centers: Optional[dict[str, float]] = None
    just_saw_header = False
    skip_next_tax_summary_subheader = False
    stop_all_pages = False

    for line in lines:
        if stop_all_pages:
            break

        line_str = " ".join(t.text for t in line)

        # Stop permanently if we reach an attached e-Way Bill section/page
        if re.search(r"^\s*e[\s-]*Way\s+Bill\b", line_str, re.IGNORECASE) and items:
            stop_all_pages = True
            break

        if skip_next_tax_summary_subheader:
            skip_next_tax_summary_subheader = False
            continue

        # Detect HSN/Tax summary table header (has HSN + CGST/SGST without Qty/Description)
        line_lower = line_str.lower()
        if ("cgst" in line_lower or "sgst" in line_lower) and "qty" not in line_lower and "description" not in line_lower:
            col_centers = None
            skip_next_tax_summary_subheader = True
            continue

        detected = _detect_table_columns(line)
        if detected:
            col_centers = detected
            just_saw_header = True
            continue

        if col_centers is None:
            continue

        # Skip 2nd line of a two-line table header (e.g. "Code Of Goods No (M.T.) % Amt")
        if just_saw_header:
            just_saw_header = False
            words_lower = [t.text.lower() for t in line]
            if all(_SUBHEADER_RE.match(w) for w in words_lower):
                continue

        if _TABLE_STOP_RE.search(line_str):
            col_centers = None
            continue

        if _TAX_ROW_RE.search(line_str):
            tax_info = _parse_tax_row_info(line_str)
            if tax_info:
                tkey, rfloat, rstr, tamt = tax_info
                if tamt is not None and tkey not in table_taxes:
                    table_taxes[tkey] = (rfloat, rstr, tamt)
            continue

        if re.match(r"^\s*Total\b", line_str, re.IGNORECASE) and not re.search(
            r"\b(?:Coal|Rod|Bag|Cement|Steel|Item)\b", line_str, re.IGNORECASE
        ):
            col_centers = None
            continue

        buckets: dict[str, list[str]] = {k: [] for k in col_centers}
        for tok in line:
            col = _assign_token_to_column(tok, col_centers)
            buckets[col].append(tok.text)

        serial_raw = " ".join(buckets.get("serial", [])).strip()
        desc = " ".join(buckets.get("description", [])).strip()
        hsn_raw = " ".join(buckets.get("hsn", [])).strip()
        qty_tokens = buckets.get("qty", [])
        qty_raw = " ".join(qty_tokens).strip()
        unit_raw = " ".join(buckets.get("unit", [])).strip()
        rate_tokens = buckets.get("rate", [])
        rate_raw = " ".join(rate_tokens).strip()
        amt_tokens = buckets.get("amount", [])
        veh_raw = " ".join(buckets.get("vehicle", [])).strip()

        if veh_raw and not table_vehicle:
            table_vehicle = clean_vehicle(veh_raw)

        # Capture inline CGST/SGST/IGST columns if present in the items table
        for tkey in ("cgst", "sgst", "igst"):
            t_toks = buckets.get(tkey, [])
            if len(t_toks) >= 2 and tkey not in table_taxes:
                r_val = parse_amount(t_toks[0])
                a_val = parse_amount(t_toks[-1])
                if a_val is not None:
                    table_taxes[tkey] = (r_val, f"{r_val}%" if r_val is not None else None, a_val)

        qty = parse_amount(qty_tokens[0]) if qty_tokens else None
        rate = parse_amount(rate_tokens[0]) if rate_tokens else None
        amount = parse_amount(amt_tokens[-1]) if amt_tokens else None

        unit: Optional[str] = None
        if unit_raw and not re.match(r"^[\d.,]+$", unit_raw):
            unit_toks = [u for u in unit_raw.split() if u.isalpha() and u.lower() != "per"]
            if unit_toks:
                unit = unit_toks[0]
        if not unit and qty_raw:
            unit_m = re.search(r"\d+(?:\.\d+)?\s*([A-Za-z]+)", qty_raw)
            if unit_m:
                unit = unit_m.group(1)
        if not unit and rate_raw:
            unit_m = re.search(r"\d+(?:\.\d+)?\s*([A-Za-z]+)", rate_raw)
            if unit_m:
                unit = unit_m.group(1)

        hsn_val: Optional[str] = None
        if hsn_raw:
            hsn_m = re.search(r"\b(\d{4,8})\b", hsn_raw)
            if hsn_m:
                hsn_val = hsn_m.group(1)

        if desc and qty is None and rate is None and amount is None and items:
            if not re.match(r"^[\W_]+$", desc) and not re.match(r"^\(TCS\b", desc, re.I):
                prev_desc = items[-1].description or ""
                items[-1].description = f"{prev_desc} {desc}".strip()
            continue

        numeric_count = sum(v is not None for v in (qty, rate, amount))
        if numeric_count >= 2 or (numeric_count == 1 and (desc or hsn_val)):
            serial_no: Optional[int] = None
            if serial_raw:
                s_num = parse_amount(serial_raw)
                if s_num is not None and 1 <= s_num <= 999:
                    serial_no = int(s_num)
            if serial_no is None:
                serial_no = len(items) + 1

            items.append(
                LineItem(
                    serial_no=serial_no,
                    description=desc or None,
                    hsn_code=hsn_val,
                    quantity=qty,
                    unit=unit,
                    rate=rate,
                    amount=amount,
                )
            )

    return items, table_taxes, table_vehicle
