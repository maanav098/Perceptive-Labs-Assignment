import re
from typing import Callable, Optional

from rapidfuzz import fuzz

from app.schemas.pdf_schemas import InvoiceData, Party, TaxSummary
from app.services.direct.models import WordToken
from app.services.direct.normalize import (
    clean_gstin,
    clean_vehicle,
    parse_amount,
    parse_date,
)

# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

GSTIN_RE = re.compile(
    r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b",
    re.IGNORECASE,
)

VEHICLE_RE = re.compile(
    r"\b([A-Z]{2}[\s\-]?[0-9]{1,2}[\s\-]?[A-Z]{1,3}[\s\-]?[0-9]{4})\b"
)

EWAY_BILL_RE = re.compile(
    r"\b(?:E[\s-]?Way\s*Bill\s*(?:No\.?|Number)?|E\s*WAY\s*NO\.?)\s*[:#-]?\s*([0-9]{12})\b",
    re.IGNORECASE,
)

IRN_RE = re.compile(r"\b([a-f0-9]{64})\b", re.IGNORECASE)

DATE_TOKEN_RE = re.compile(
    r"\b("
    r"(?:0?[1-9]|[12][0-9]|3[01])[/\-.](?:0?[1-9]|1[0-2])[/\-.](?:19|20)?\d{2}"
    r"|(?:19|20)\d{2}[/\-.](?:0?[1-9]|1[0-2])[/\-.](?:0?[1-9]|[12][0-9]|3[01])"
    r"|(?:0?[1-9]|[12][0-9]|3[01])[\s\-/](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*[\s,\-/]+(?:19|20)?\d{2}"
    r")\b",
    re.IGNORECASE,
)

AMOUNT_IN_WORDS_RE = re.compile(
    r"\b((?:INR|Rupees|Rs\.?)\s+[A-Za-z\s,&\-]+?\bOnly)\b",
    re.IGNORECASE,
)

STATE_CODES: dict[str, str] = {
    "01": "Jammu & Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra & Nagar Haveli and Daman & Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman & Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
}


# ---------------------------------------------------------------------------
# Synonym lists & safe label matching
# ---------------------------------------------------------------------------

INVOICE_NO_SYNONYMS = ["invoice no", "bill no", "inv no", "voucher no", "invoice number"]
DATE_SYNONYMS = ["invoice date", "dated", "date"]
ORDER_NO_SYNONYMS = ["order no", "buyer's order no", "po no", "purchase order no"]
ORDER_DATE_SYNONYMS = ["order date", "po date"]
VEHICLE_SYNONYMS = ["vehicle no", "motor vehicle no", "truck no", "lorry no"]
TAXABLE_SYNONYMS = ["sub total", "subtotal", "taxable value", "assessable value", "taxable amount"]
CGST_SYNONYMS = ["cgst", "central tax"]
SGST_SYNONYMS = ["sgst", "state/ut tax", "sgst/utgst", "state tax"]
IGST_SYNONYMS = ["igst", "integrated tax"]
CESS_SYNONYMS = ["cess", "compensation cess", "gst compensation cess"]
TCS_SYNONYMS = ["tcs", "tax collected at source"]
ROUND_OFF_SYNONYMS = ["round off", "rounding off"]
TOTAL_SYNONYMS = ["grand total", "total invoice value", "bill amount", "net payable", "total amount", "total"]


def _safe_extract(
    fn: Callable[[], object],
    field_name: str,
    warnings: list[str],
    default: object = None,
) -> object:
    """Wrap a field extractor so exceptions become default + warning."""
    try:
        return fn()
    except Exception as exc:
        warnings.append(f"Field '{field_name}' extraction error: {exc}")
        return default


def _match_label_in_line(line_lower: str, synonyms: list[str], threshold: int = 85) -> Optional[tuple[str, int]]:
    """Find a synonym in line_lower using word-boundary regex (or fuzzy for >=6-char phrases).

    Returns (matched_synonym, start_index) or None.
    """
    for syn in synonyms:
        m = re.search(rf"(?<![a-z0-9]){re.escape(syn)}(?![a-z0-9])", line_lower)
        if m:
            return syn, m.start()

    for syn in synonyms:
        if len(syn) >= 6 and fuzz.partial_ratio(syn, line_lower) >= threshold:
            # Approximate start index
            first_word = syn.split()[0]
            pos = line_lower.find(first_word[:3])
            return syn, max(0, pos)
    return None


def _find_anchor_value_spatial(
    lines: list[list[WordToken]],
    synonyms: list[str],
    validator: Callable[[str], Optional[str]],
) -> Optional[str]:
    """Find label in lines, then look RIGHT on same line and BELOW on next lines."""
    for idx, line in enumerate(lines):
        line_str = " ".join(t.text for t in line)
        line_lower = line_str.lower()
        hit = _match_label_in_line(line_lower, synonyms)
        if not hit:
            continue
        matched_syn, pos = hit

        # 1. Look to the RIGHT on the same line after the label
        right_text = line_str[pos + len(matched_syn) :]
        right_text = re.sub(r"^[\s:#\-./]+", "", right_text).strip()
        if right_text:
            val = validator(right_text)
            if val is not None:
                return val

        # 2. Look BELOW on the next 1-2 lines (Tally box layouts)
        syn_words = set(matched_syn.split())
        label_tokens = [
            t for t in line if t.text.lower().strip(":#.") in syn_words
        ]
        lx0 = min((t.x0 for t in label_tokens), default=line[0].x0)
        lx1 = max((t.x1 for t in label_tokens), default=line[-1].x1)
        l_page = line[0].page

        for offset in (1, 2):
            if idx + offset >= len(lines):
                break
            next_line = lines[idx + offset]
            if next_line[0].page != l_page:
                break
            near_tokens = [
                t for t in next_line if t.x1 >= lx0 - 20 and t.x0 <= lx1 + 80
            ]
            if not near_tokens:
                continue
            candidate_str = " ".join(t.text for t in near_tokens).strip()
            val = validator(candidate_str)
            if val is not None:
                return val

    return None


# ---------------------------------------------------------------------------
# Validators for spatial anchor candidates
# ---------------------------------------------------------------------------


def _validate_code_token(text: str) -> Optional[str]:
    m = re.search(r"\b([A-Z0-9][A-Z0-9/\-]{1,29})\b", text, re.IGNORECASE)
    if not m:
        return None
    cand = m.group(1).strip(".,;:")
    if cand.lower() in {"no", "date", "dated", "invoice", "bill", "number", "dt", "of", "e-way"}:
        return None
    if any(ch.isdigit() for ch in cand):
        return cand
    return None


def _validate_date_str(text: str) -> Optional[str]:
    m = DATE_TOKEN_RE.search(text)
    if not m:
        return None
    return parse_date(m.group(1))


def _validate_vehicle_str(text: str) -> Optional[str]:
    m = VEHICLE_RE.search(text)
    if not m:
        return None
    return clean_vehicle(m.group(1))


# ---------------------------------------------------------------------------
# Party (seller, billed_to, shipped_to) extraction
# ---------------------------------------------------------------------------


def _build_party(gstin: Optional[str], name: Optional[str] = None, address: Optional[str] = None) -> Party:
    sc = gstin[:2] if gstin else None
    return Party(
        name=name,
        address=address,
        gstin=gstin,
        pan=gstin[2:12] if gstin else None,
        state=STATE_CODES.get(sc) if sc else None,
        state_code=sc,
    )


def _clean_company_name(raw: str) -> str:
    cleaned = re.sub(
        r"^(?:Bill\s*To\s*[:\-]?\s*|Buyer\s*(?:\(Bill\s*to\))?\s*[:\-]?\s*|M/s\.?\s*[:\-]?\s*|For\s*,?\s*)",
        "",
        raw,
        flags=re.IGNORECASE,
    ).strip(" :,-")
    # Strip trailing right-column invoice/eway labels if on the same line
    cleaned = re.split(
        r"\s+(?:Invoice\s*No|Inv\.?\s*No|e-Way|Dated|Date\s*:)",
        cleaned,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip(" :,-")
    return cleaned


def _extract_buyer_name(lines: list[list[WordToken]], line_strings: list[str]) -> Optional[str]:
    """Find buyer/billed_to company name near Buyer/Bill To/M/s markers."""
    buyer_marker = re.compile(
        r"\b(?:Bill\s*To|Billed\s*To|Buyer\s*(?:\(Bill\s*to\))?|Buyer\s*To\s*Party)\b",
        re.IGNORECASE,
    )
    for i, line_str in enumerate(line_strings):
        if buyer_marker.search(line_str):
            # Check same line after "Bill To :"
            after = _clean_company_name(line_str)
            if len(after) >= 5 and re.search(r"[A-Za-z]{3,}", after) and not re.search(
                r"\b(?:Ship\s*To|Party|Address|GSTIN)\b", after, re.I
            ):
                # If duplicated ("Sanmati Coal ... M/s. : Sanmati Coal ..."), take first half
                m_dup = re.split(r"\s+M/s\.?\s*[:\-]?\s*", after, maxsplit=1, flags=re.I)
                return m_dup[0].strip()

            # Check next 1-2 lines
            for j in range(i + 1, min(len(line_strings), i + 3)):
                cand = _clean_company_name(line_strings[j])
                m_dup = re.split(r"\s+M/s\.?\s*[:\-]?\s*", cand, maxsplit=1, flags=re.I)
                cand = m_dup[0].strip()
                if len(cand) >= 5 and re.search(r"[A-Za-z]{3,}", cand):
                    return cand

    # Fallback: M/s. line
    for line_str in line_strings:
        if re.search(r"\bM/s\.?\s*[:\-]?", line_str, re.I):
            cand = _clean_company_name(line_str)
            m_dup = re.split(r"\s+M/s\.?\s*[:\-]?\s*", cand, maxsplit=1, flags=re.I)
            cand = m_dup[0].strip()
            if len(cand) >= 5:
                return cand
    return None


def _extract_parties(
    lines: list[list[WordToken]],
    line_strings: list[str],
    searchable_text: str,
) -> tuple[Party, Party, Party]:
    """Extract seller, billed_to, and shipped_to Party objects."""
    gstins: list[str] = []
    for raw in GSTIN_RE.findall(searchable_text):
        g = clean_gstin(raw)
        if g and g not in gstins:
            gstins.append(g)

    buyer_kw = re.compile(
        r"\b(?:buyer|bill\s*to|billed\s*to|m/s|consignee|recipient)\b",
        re.IGNORECASE,
    )
    ship_kw = re.compile(r"\b(?:ship\s*to|shipped\s*to|delivery\s*at)\b", re.IGNORECASE)
    seller_kw = re.compile(r"\b(?:seller|supplier|vendor|for\s*,)\b", re.IGNORECASE)

    seller_gstin: Optional[str] = None
    buyer_gstin: Optional[str] = None
    ship_gstin: Optional[str] = None

    for i, line in enumerate(line_strings):
        found = [clean_gstin(m) for m in GSTIN_RE.findall(line)]
        found = [g for g in found if g]
        if not found:
            continue
        ctx = " ".join(line_strings[max(0, i - 12) : min(len(line_strings), i + 2)])
        # If both seller & buyer GSTINs appear on the same line, left is usually seller if SUPPLIER is on left
        if len(found) >= 2 and re.search(r"\b(?:supplier|seller)\b", ctx, re.I):
            if seller_gstin is None:
                seller_gstin = found[0]
            if buyer_gstin is None and found[1] != seller_gstin:
                buyer_gstin = found[1]
            continue
        for g in found:
            if buyer_kw.search(ctx) and buyer_gstin is None and g != seller_gstin:
                buyer_gstin = g
            elif ship_kw.search(ctx) and not buyer_kw.search(ctx) and ship_gstin is None:
                ship_gstin = g
            elif seller_kw.search(ctx) and seller_gstin is None and g != buyer_gstin:
                seller_gstin = g

    for g in gstins:
        if seller_gstin is None and g != buyer_gstin:
            seller_gstin = g
        elif buyer_gstin is None and g != seller_gstin:
            buyer_gstin = g

    # Seller name: prefer top uppercase company line (lines 0..8) or "For, <NAME>"
    seller_name: Optional[str] = None
    for_m = re.search(r"\bFor\s*,\s*([^\n]+)", searchable_text)
    if for_m:
        seller_name = _clean_company_name(for_m.group(1))
    if not seller_name:
        for line in line_strings[:10]:
            cand = _clean_company_name(line)
            if len(cand) >= 6 and not re.search(
                r"TAX\s*INVOICE|GSTIN|ORIGINAL|IRN|ACK\s*NO|E-INVOICE", cand, re.I
            ):
                letters = [c for c in cand if c.isalpha()]
                if letters and sum(c.isupper() for c in letters) / len(letters) >= 0.75:
                    seller_name = cand
                    break

    buyer_name = _extract_buyer_name(lines, line_strings)

    seller = _build_party(seller_gstin, name=seller_name)
    billed_to = _build_party(buyer_gstin, name=buyer_name)
    shipped_to = _build_party(ship_gstin) if ship_gstin else Party()
    return seller, billed_to, shipped_to


# ---------------------------------------------------------------------------
# Tax & totals extraction
# ---------------------------------------------------------------------------


def _extract_tax_line_value(
    line_strings: list[str],
    synonyms: list[str],
    take_last: bool = False,
) -> tuple[Optional[float], Optional[str], Optional[float]]:
    """Find (rate_float, rate_str, amount) for a tax or total label."""
    matches: list[tuple[Optional[float], Optional[str], float]] = []
    for line in line_strings:
        lower = line.lower()
        hit = _match_label_in_line(lower, synonyms, threshold=85)
        if not hit:
            continue
        matched_syn, pos = hit
        if "description" in lower and "amount" in lower:
            continue
        if "in words" in lower or "chargeable" in lower:
            continue
        if "gross value" in lower or "before compensat" in lower or "afer compensat" in lower or "after compensat" in lower:
            continue

        # Only look at text AFTER the matched label (avoids left-column Bank A/c numbers)
        tail = line[pos + len(matched_syn) :]
        # Strip percentage tokens so "TCS @ 1%" without an amount doesn't return 1.0 as amount
        tail_no_pct = re.sub(r"\d+(?:\.\d+)?\s*%", "", tail)
        nums = re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", tail_no_pct)
        if not nums:
            continue
        amt = parse_amount(nums[-1])
        if amt is None:
            continue

        rate_float: Optional[float] = None
        rate_str: Optional[str] = None
        cess_m = re.search(r"(\d+(?:\.\d+)?\s*/\s*[A-Z]+)", tail, re.IGNORECASE)
        if cess_m:
            rate_str = re.sub(r"\s+", "", cess_m.group(1)).upper()
        else:
            pct_m = re.search(r"(\d+(?:\.\d+)?)\s*%", tail)
            if pct_m:
                rate_float = parse_amount(pct_m.group(1))
                rate_str = f"{pct_m.group(1)}%"

        matches.append((rate_float, rate_str, amt))

    if not matches:
        return None, None, None
    return matches[-1] if take_last else matches[0]


def extract_all_fields(
    lines: list[list[WordToken]],
    line_strings: list[str],
    searchable_text: str,
    table_taxes: dict[str, tuple[Optional[float], Optional[str], Optional[float]]],
    table_vehicle: Optional[str],
    warnings: list[str],
) -> InvoiceData:
    """Populate InvoiceData using regex, fuzzy label anchors, and table tax rows."""
    invoice_number = _safe_extract(
        lambda: _find_anchor_value_spatial(lines, INVOICE_NO_SYNONYMS, _validate_code_token),
        "invoice_number",
        warnings,
    )
    invoice_date = _safe_extract(
        lambda: _find_anchor_value_spatial(lines, DATE_SYNONYMS, _validate_date_str)
        or (
            parse_date(DATE_TOKEN_RE.search(searchable_text).group(1))
            if DATE_TOKEN_RE.search(searchable_text)
            else None
        ),
        "invoice_date",
        warnings,
    )
    order_number = _safe_extract(
        lambda: _find_anchor_value_spatial(lines, ORDER_NO_SYNONYMS, _validate_code_token),
        "order_number",
        warnings,
    )
    order_date = _safe_extract(
        lambda: _find_anchor_value_spatial(lines, ORDER_DATE_SYNONYMS, _validate_date_str),
        "order_date",
        warnings,
    )
    vehicle_number = _safe_extract(
        lambda: _find_anchor_value_spatial(lines, VEHICLE_SYNONYMS, _validate_vehicle_str)
        or table_vehicle
        or (
            clean_vehicle(VEHICLE_RE.search(searchable_text).group(1))
            if VEHICLE_RE.search(searchable_text)
            else None
        ),
        "vehicle_number",
        warnings,
    )

    eway_m = EWAY_BILL_RE.search(searchable_text)
    irn_m = IRN_RE.search(searchable_text)
    words_m = AMOUNT_IN_WORDS_RE.search(searchable_text)

    seller, billed_to, shipped_to = _safe_extract(
        lambda: _extract_parties(lines, line_strings, searchable_text),
        "parties",
        warnings,
        default=(Party(), Party(), Party()),
    )

    _, _, taxable_value = _extract_tax_line_value(line_strings, TAXABLE_SYNONYMS)

    cgst_rate, _, cgst_amount = table_taxes.get(
        "cgst", _extract_tax_line_value(line_strings, CGST_SYNONYMS)
    )
    sgst_rate, _, sgst_amount = table_taxes.get(
        "sgst", _extract_tax_line_value(line_strings, SGST_SYNONYMS)
    )
    igst_rate, _, igst_amount = table_taxes.get(
        "igst", _extract_tax_line_value(line_strings, IGST_SYNONYMS)
    )
    _, cess_rate, cess_amount = table_taxes.get(
        "cess", _extract_tax_line_value(line_strings, CESS_SYNONYMS)
    )
    tcs_rate, _, tcs_amount = table_taxes.get(
        "tcs", _extract_tax_line_value(line_strings, TCS_SYNONYMS)
    )
    _, _, round_off = table_taxes.get(
        "round_off", _extract_tax_line_value(line_strings, ROUND_OFF_SYNONYMS)
    )
    # For total_amount, prefer Grand Total / Total Invoice Value / Bill Amount first; fall back to Total
    _, _, total_amount = _extract_tax_line_value(
        line_strings,
        ["grand total", "total invoice value", "bill amount", "net payable", "total amount"],
        take_last=True,
    )
    if total_amount is None:
        _, _, total_amount = _extract_tax_line_value(line_strings, ["total"], take_last=True)

    gst_parts = [v for v in (cgst_amount, sgst_amount, igst_amount) if v is not None]
    total_gst = round(sum(gst_parts), 2) if gst_parts else None

    tax_summary = TaxSummary(
        taxable_value=taxable_value,
        cgst_rate=cgst_rate,
        cgst_amount=cgst_amount,
        sgst_rate=sgst_rate,
        sgst_amount=sgst_amount,
        igst_rate=igst_rate,
        igst_amount=igst_amount,
        cess_rate=cess_rate,
        cess_amount=cess_amount,
        tcs_rate=tcs_rate,
        tcs_amount=tcs_amount,
        total_gst=total_gst,
        round_off=round_off,
    )

    return InvoiceData(
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        order_number=order_number,
        order_date=order_date,
        vehicle_number=vehicle_number,
        eway_bill_number=eway_m.group(1) if eway_m else None,
        irn=irn_m.group(1) if irn_m else None,
        seller=seller,
        billed_to=billed_to,
        shipped_to=shipped_to,
        tax=tax_summary,
        total_amount=total_amount,
        amount_in_words=re.sub(r"\s+", " ", words_m.group(1)).strip() if words_m else None,
    )
