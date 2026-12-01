import asyncio

import httpx
import pymupdf

from app.main import app
from app.services.direct import extract_invoice


def _build_invoice_pdf(
    *,
    bad_math: bool = False,
    as_scanned_image: bool = False,
) -> bytes:
    """Create a synthetic Indian GST invoice PDF in memory for testing."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)

    page.insert_text((40, 50), "TAX INVOICE", fontsize=16)
    page.insert_text((40, 75), "ACME TRADERS PVT LTD", fontsize=10)
    page.insert_text((40, 95), "Seller GSTIN: 27AABCU9603R1ZM", fontsize=10)

    page.insert_text((340, 80), "Invoice No: INV-2026-0042", fontsize=10)
    page.insert_text((340, 95), "Invoice Date: 01/12/2026", fontsize=10)
    page.insert_text((340, 110), "Vehicle No: MH12AB1234", fontsize=10)

    page.insert_text((40, 130), "Bill To:", fontsize=10)
    page.insert_text((40, 145), "BETA CONSTRUCTIONS", fontsize=10)
    page.insert_text((40, 160), "Buyer GSTIN: 29AAACP1234A1Z5", fontsize=10)

    y_hdr = 195
    page.insert_text((40, y_hdr), "Description", fontsize=10)
    page.insert_text((230, y_hdr), "HSN", fontsize=10)
    page.insert_text((310, y_hdr), "Qty", fontsize=10)
    page.insert_text((390, y_hdr), "Rate", fontsize=10)
    page.insert_text((480, y_hdr), "Amount", fontsize=10)

    page.insert_text((40, 220), "Steel Rod", fontsize=10)
    page.insert_text((230, 220), "7214", fontsize=10)
    page.insert_text((310, 220), "10", fontsize=10)
    page.insert_text((390, 220), "500.00", fontsize=10)
    page.insert_text((480, 220), "5500.00" if bad_math else "5000.00", fontsize=10)

    page.insert_text((40, 240), "Cement Bag", fontsize=10)
    page.insert_text((230, 240), "2523", fontsize=10)
    page.insert_text((310, 240), "5", fontsize=10)
    page.insert_text((390, 240), "400.00", fontsize=10)
    page.insert_text((480, 240), "2000.00", fontsize=10)

    page.insert_text((360, 280), "Sub Total: 7000.00", fontsize=10)
    page.insert_text((360, 300), "CGST @ 9%: 630.00", fontsize=10)
    page.insert_text(
        (360, 320),
        "SGST @ 9%: 600.00" if bad_math else "SGST @ 9%: 630.00",
        fontsize=10,
    )
    page.insert_text((360, 345), "Grand Total: 8260.00", fontsize=11)

    if not as_scanned_image:
        pdf_bytes = doc.tobytes()
        doc.close()
        return pdf_bytes

    pix = page.get_pixmap(dpi=200)
    png_bytes = pix.tobytes("png")
    doc.close()

    scanned_doc = pymupdf.open()
    scanned_page = scanned_doc.new_page(width=595, height=842)
    scanned_page.insert_image(scanned_page.rect, stream=png_bytes)
    scanned_bytes = scanned_doc.tobytes()
    scanned_doc.close()
    return scanned_bytes


def test_native_pdf_extraction_success():
    pdf_bytes = _build_invoice_pdf(bad_math=False)
    result = extract_invoice(pdf_bytes, filename="sample.pdf")

    assert result.method == "direct"
    assert result.filename == "sample.pdf"
    assert result.text_source == "text_layer"
    assert result.warnings == []

    data = result.data
    assert data.invoice_number == "INV-2026-0042"
    assert data.invoice_date == "2026-12-01"
    assert data.vehicle_number == "MH12AB1234"
    assert data.seller.gstin == "27AABCU9603R1ZM"
    assert data.seller.pan == "AABCU9603R"
    assert data.seller.state_code == "27"
    assert data.billed_to.gstin == "29AAACP1234A1Z5"

    assert len(data.line_items) == 2
    assert data.line_items[0].serial_no == 1
    assert data.line_items[0].description == "Steel Rod"
    assert data.line_items[0].hsn_code == "7214"
    assert data.line_items[0].quantity == 10.0
    assert data.line_items[0].rate == 500.0
    assert data.line_items[0].amount == 5000.0

    assert data.line_items[1].serial_no == 2
    assert data.line_items[1].description == "Cement Bag"
    assert data.line_items[1].quantity == 5.0
    assert data.line_items[1].rate == 400.0
    assert data.line_items[1].amount == 2000.0

    assert data.tax.taxable_value == 7000.0
    assert data.tax.cgst_rate == 9.0
    assert data.tax.cgst_amount == 630.0
    assert data.tax.sgst_rate == 9.0
    assert data.tax.sgst_amount == 630.0
    assert data.tax.total_gst == 1260.0
    assert data.total_amount == 8260.0


def test_arithmetic_check_detects_mismatches():
    pdf_bytes = _build_invoice_pdf(bad_math=True)
    result = extract_invoice(pdf_bytes, filename="bad_math.pdf")

    assert len(result.warnings) >= 4
    joined = " | ".join(result.warnings)
    assert "Row 1 arithmetic mismatch" in joined
    assert "Items sum" in joined
    assert "CGST" in joined
    assert "Totals mismatch" in joined


def test_scanned_pdf_triggers_rapidocr():
    pdf_bytes = _build_invoice_pdf(as_scanned_image=True)
    result = extract_invoice(pdf_bytes, filename="scanned.pdf")

    assert result.text_source == "ocr"
    assert result.data.seller.gstin == "27AABCU9603R1ZM"
    assert result.data.invoice_number == "INV-2026-0042"
    assert result.data.total_amount == 8260.0
    assert result.data.tax.taxable_value == 7000.0
    assert len(result.data.line_items) >= 1


def test_extract_endpoint_valid_and_invalid():
    async def _run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            health = await client.get("/health")
            assert health.status_code == 200
            assert health.json() == {"status": "ok"}

            pdf_bytes = _build_invoice_pdf()
            resp = await client.post(
                "/api/extract/direct",
                files={"file": ("invoice.pdf", pdf_bytes, "application/pdf")},
            )
            assert resp.status_code == 200
            payload = resp.json()
            assert payload["method"] == "direct"
            assert payload["data"]["invoice_number"] == "INV-2026-0042"
            assert payload["warnings"] == []

            bad_resp = await client.post(
                "/api/extract/direct",
                files={"file": ("notes.txt", b"hello", "text/plain")},
            )
            assert bad_resp.status_code == 400

    asyncio.run(_run())
