import re
from datetime import datetime
from typing import Optional

from dateutil import parser as dateutil_parser

# 15-character Indian GSTIN: 2 digits state + 5 alpha + 4 digits + 1 alpha + 1 alnum + Z + 1 alnum
GSTIN_PATTERN = re.compile(
    r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"
)

# Indian vehicle registration: e.g. GJ03BZ6663, MH12AB1234, GJ02ZZ7981
VEHICLE_PATTERN = re.compile(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{1,3}[0-9]{4}$")


def parse_amount(raw: Optional[str]) -> Optional[float]:
    """Parse Indian or standard formatted currency/number strings into float.

    Examples:
        '₹ 2,25,406.00' -> 225406.0
        'Rs. 189,130.50' -> 189130.5
        '(0.26)' or '-0.26' -> -0.26
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None

    # Remove currency symbols, 'Rs.', 'INR', spaces
    s = re.sub(r"(?:₹|Rs\.?|INR|\$)", "", s, flags=re.IGNORECASE).strip()
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1].strip()

    s = s.replace(",", "").strip()
    match = re.search(r"[-+]?\d+(?:\.\d+)?", s)
    if not match:
        return None
    try:
        val = float(match.group(0))
        return -abs(val) if negative else val
    except ValueError:
        return None


def parse_date(raw: Optional[str]) -> Optional[str]:
    """Parse day-first or named-month invoice dates into ISO YYYY-MM-DD format.

    Handles:
        '01/12/2025' -> '2025-12-01'
        '04/Dec/2025' -> '2025-12-04'
        '1-Jun-25' -> '2025-06-01'
        '2025-12-01' -> '2025-12-01'
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None

    # Clean ordinal suffixes (1st, 2nd, etc.) and extra whitespace
    s = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s.replace(",", " ")).strip()

    # Check ISO YYYY-MM-DD directly first so dayfirst=True doesn't flip it
    if re.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}$", s):
        try:
            return datetime.strptime(s.replace("/", "-"), "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            pass

    try:
        dt = dateutil_parser.parse(s, dayfirst=True, fuzzy=False)
        return dt.strftime("%Y-%m-%d")
    except (ValueError, TypeError, OverflowError):
        return None


def clean_gstin(raw: Optional[str]) -> Optional[str]:
    """Normalize and validate a 15-character Indian GSTIN. Returns None if invalid."""
    if not raw:
        return None
    cleaned = re.sub(r"[\s\-]", "", str(raw)).upper()
    if GSTIN_PATTERN.match(cleaned):
        return cleaned
    return None


def is_valid_gstin(gstin: Optional[str]) -> bool:
    """Return True if gstin is a valid 15-char Indian GSTIN."""
    return clean_gstin(gstin) is not None


def clean_vehicle(raw: Optional[str]) -> Optional[str]:
    """Normalize an Indian vehicle registration number (uppercase, no spaces/hyphens)."""
    if not raw:
        return None
    cleaned = re.sub(r"[\s\-./]", "", str(raw)).upper()
    if VEHICLE_PATTERN.match(cleaned):
        return cleaned
    return None
