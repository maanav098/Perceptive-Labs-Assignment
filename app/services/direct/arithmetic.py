from typing import Optional

from app.schemas.pdf_schemas import InvoiceData, LineItem
from app.services.direct.models import WordToken
from app.services.direct.normalize import is_valid_gstin, parse_amount


def arithmetic_fallback(
    tokens: list[WordToken],
    data: InvoiceData,
) -> None:
    """When table parsing yields no line items, search page numbers for qty*rate=amount."""
    if data.line_items:
        return

    nums: list[float] = []
    for tok in tokens:
        val = parse_amount(tok.text)
        if val is not None and val > 0:
            nums.append(val)

    # Deduplicate while keeping order, limit search space for speed
    unique_nums = list(dict.fromkeys(nums))[:60]

    for i, q in enumerate(unique_nums):
        for j, r in enumerate(unique_nums):
            if i == j:
                continue
            prod = q * r
            for k, amt in enumerate(unique_nums):
                if k in (i, j):
                    continue
                if amt > 10.0 and abs(prod - amt) <= 1.0:
                    data.line_items.append(
                        LineItem(
                            serial_no=1,
                            quantity=q,
                            rate=r,
                            amount=amt,
                        )
                    )
                    if data.tax.taxable_value is None:
                        data.tax.taxable_value = amt
                    return


def run_arithmetic_checks(data: InvoiceData) -> list[str]:
    """Validate arithmetic consistency and required fields, returning warnings."""
    warnings: list[str] = []
    tax = data.tax

    # 1. Per-item qty * rate == amount (±1)
    for idx, item in enumerate(data.line_items, start=1):
        if item.quantity is not None and item.rate is not None and item.amount is not None:
            expected = round(item.quantity * item.rate, 2)
            if abs(expected - item.amount) > 1.0:
                warnings.append(
                    f"Row {idx} arithmetic mismatch: {item.quantity} * {item.rate} = {expected}, extracted {item.amount}"
                )

    # 2. Sum of items == taxable_value (±1)
    item_amounts = [i.amount for i in data.line_items if i.amount is not None]
    if item_amounts and tax.taxable_value is not None:
        items_sum = round(sum(item_amounts), 2)
        if abs(items_sum - tax.taxable_value) > 1.0:
            warnings.append(
                f"Items sum ({items_sum}) != taxable_value ({tax.taxable_value})"
            )

    # 3. CGST == SGST
    if tax.cgst_amount is not None and tax.sgst_amount is not None:
        if abs(tax.cgst_amount - tax.sgst_amount) > 1.0:
            warnings.append(
                f"CGST ({tax.cgst_amount}) != SGST ({tax.sgst_amount})"
            )

    # 4. taxable + gst + cess + tcs + round_off == total_amount (±2)
    if tax.taxable_value is not None and data.total_amount is not None:
        expected_total = (
            tax.taxable_value
            + (tax.total_gst or 0.0)
            + (tax.cess_amount or 0.0)
            + (tax.tcs_amount or 0.0)
            + (tax.round_off or 0.0)
        )
        if abs(expected_total - data.total_amount) > 2.0:
            warnings.append(
                f"Totals mismatch: computed {round(expected_total, 2)} != total_amount {data.total_amount}"
            )

    # 5. GSTIN validity & seller != buyer
    if data.seller.gstin and not is_valid_gstin(data.seller.gstin):
        warnings.append(f"Invalid seller GSTIN: {data.seller.gstin}")
    if data.billed_to.gstin and not is_valid_gstin(data.billed_to.gstin):
        warnings.append(f"Invalid billed_to GSTIN: {data.billed_to.gstin}")
    if (
        data.seller.gstin
        and data.billed_to.gstin
        and data.seller.gstin == data.billed_to.gstin
    ):
        warnings.append(f"seller.gstin == billed_to.gstin ({data.seller.gstin})")

    # 6. Required fields null check
    required_checks: list[tuple[str, Optional[object]]] = [
        ("invoice_number", data.invoice_number),
        ("invoice_date", data.invoice_date),
        ("seller.name", data.seller.name),
        ("billed_to.name", data.billed_to.name),
        ("total_amount", data.total_amount),
    ]
    for field_name, val in required_checks:
        if val is None or (isinstance(val, str) and not val.strip()):
            warnings.append(f"Missing required field: {field_name}")

    return warnings
