import json
from pathlib import Path

import pytest

from app.services.direct import extract_invoice

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_pdfs"
GOLDEN_DIR = ROOT / "tests" / "golden"


@pytest.mark.parametrize(
    ("pdf_name", "golden_name"),
    [
        ("SalesBill_GT_12399.PDF", "SalesBill_GT_12399.json"),
        ("INV-1598.pdf", "INV-1598.json"),
        ("Sales_2775 SANMAT.pdf", "Sales_2775_SANMAT.json"),
    ],
)
def test_golden_digital_invoices(pdf_name: str, golden_name: str):
    pdf_bytes = (SAMPLE_DIR / pdf_name).read_bytes()
    expected = json.loads((GOLDEN_DIR / golden_name).read_text(encoding="utf-8"))

    res = extract_invoice(pdf_bytes, filename=pdf_name)
    assert res.method == "direct"
    assert res.text_source == "text_layer"
    assert res.warnings == []

    d = res.data
    assert d.invoice_number == expected["invoice_number"]
    assert d.invoice_date == expected["invoice_date"]
    assert d.vehicle_number == expected["vehicle_number"]
    assert d.seller.name == expected["seller_name"]
    assert d.seller.gstin == expected["seller_gstin"]
    assert d.billed_to.gstin == expected["billed_to_gstin"]
    if "billed_to_name" in expected:
        assert d.billed_to.name == expected["billed_to_name"]

    assert len(d.line_items) >= 1
    item = d.line_items[0]
    assert expected["item_description_contains"].lower() in (item.description or "").lower()
    assert item.hsn_code == expected["item_hsn"]
    assert item.quantity == pytest.approx(expected["item_qty"], abs=0.01)
    if "item_unit" in expected:
        assert item.unit == expected["item_unit"]
    assert item.rate == pytest.approx(expected["item_rate"], abs=0.01)
    assert item.amount == pytest.approx(expected["item_amount"], abs=0.01)

    assert d.tax.taxable_value == pytest.approx(expected["taxable_value"], abs=0.01)
    assert d.tax.cgst_rate == pytest.approx(expected["cgst_rate"], abs=0.01)
    assert d.tax.cgst_amount == pytest.approx(expected["cgst_amount"], abs=0.01)
    assert d.tax.sgst_rate == pytest.approx(expected["sgst_rate"], abs=0.01)
    assert d.tax.sgst_amount == pytest.approx(expected["sgst_amount"], abs=0.01)
    if "igst_amount" in expected:
        assert d.tax.igst_amount == pytest.approx(expected["igst_amount"], abs=0.01)
    if "cess_rate" in expected:
        assert d.tax.cess_rate == expected["cess_rate"]
    if "cess_amount" in expected:
        assert d.tax.cess_amount == pytest.approx(expected["cess_amount"], abs=0.01)
    if "tcs_rate" in expected:
        assert d.tax.tcs_rate == pytest.approx(expected["tcs_rate"], abs=0.01)
    assert d.tax.tcs_amount == pytest.approx(expected["tcs_amount"], abs=0.01)
    if "round_off" in expected:
        assert d.tax.round_off == pytest.approx(expected["round_off"], abs=0.01)
    assert d.total_amount == pytest.approx(expected["total_amount"], abs=0.01)


@pytest.mark.parametrize(
    ("file_a", "file_b"),
    [
        ("Invoice_VGIL2526ND1798.pdf", "Invoice_VGIL2526ND1798 (1).pdf"),
    ],
)
def test_duplicate_pairs_identical_output(file_a: str, file_b: str):
    res_a = extract_invoice((SAMPLE_DIR / file_a).read_bytes(), filename=file_a)
    res_b = extract_invoice((SAMPLE_DIR / file_b).read_bytes(), filename=file_b)
    assert res_a.data == res_b.data
    assert res_a.warnings == res_b.warnings
