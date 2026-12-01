# Invoice & Bill Extractor

FastAPI service for extracting structured Indian GST invoice data from PDFs.

## Route 1 — Direct extraction (non-LLM)

Deterministic, zero-LLM extraction pipeline implemented in `app/services/direct/`.

### Pipeline

1. **Ingest (`ingest.py`)**: Reads uploaded PDF bytes in memory via PyMuPDF (`pymupdf`) and extracts native word bounding boxes. Digital pages (`len(text) >= SCANNED_TEXT_THRESHOLD`) are never rendered to images.
2. **OCR Fallback (`ocr.py`)**: Scanned pages only are rendered at `OCR_DPI` (default `200`), preprocessed with OpenCV (HSV green/yellow highlighter removal + auto-deskew for skew > 1°), and passed through a module-level `RapidOCR` (`rapidocr-onnxruntime`) engine. Line boxes (`score >= 0.5`) are split into proportional `WordToken`s.
3. **Table Parsing (`tables.py`)**: Clusters `WordToken`s into visual lines, detects table headers via synonyms + `rapidfuzz`, assigns cell tokens by horizontal midpoint, routes inline tax rows (`CGST`, `SGST`, `IGST`, `Cess`, `TCS`, `Round Off`) to `TaxSummary`, and merges wrapped description lines.
4. **Field & Anchor Extraction (`fields.py`, `normalize.py`)**: Uses regex (`GSTIN`, `Vehicle`, `E-Way Bill`, `IRN`, `Amount in Words`) and spatial label anchors (looking right on the same line and below for Tally-style box layouts) with `rapidfuzz` fuzzy matching. Normalizes Indian numbers (`2,25,406.00` → `225406.0`) and day-first/named-month dates to ISO `YYYY-MM-DD`.
5. **Arithmetic Checks & Fallback (`arithmetic.py`)**: Verifies `qty × rate == amount`, `sum(items) == taxable_value`, `CGST == SGST`, `taxable + GST + cess + tcs + round_off == total_amount`, GSTIN validity, `seller.gstin != billed_to.gstin`, and required fields. Mismatches are surfaced in `warnings`.

### How to Run

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### API Example (`POST /api/extract/direct`)

```bash
curl -X POST "http://127.0.0.1:8000/api/extract/direct" \
  -F "file=@sample_pdfs/SalesBill_GT_12399.PDF"
```

### Batch Results (`outputs/direct_summary.csv`)

Run batch extraction across `sample_pdfs/`:

```bash
python scripts/run_direct.py
```

| File | Source | Fields | Warnings | Time (ms) |
| :--- | :--- | :--- | :--- | :--- |
| `13203.pdf` | `ocr` | `30/42` | `0` | `20295` |
| `6934.pdf` | `text_layer` | `29/42` | `0` | `56` |
| `GJ03BV6630 (1).pdf` | `text_layer` | `25/42` | `0` | `31` |
| `GJ03BV6630.pdf` | `text_layer` | `26/42` | `0` | `41` |
| `highlighted.pdf` | `ocr` | `25/42` | `3` | `28417` |
| `INV-1573.pdf` | `text_layer` | `29/42` | `0` | `41` |
| `INV-1598.pdf` | `text_layer` | `30/42` | `0` | `74` |
| `INVOICE3715.pdf` | `text_layer` | `28/42` | `2` | `37` |
| `Invoice_VGIL2526ND1798 (1).pdf` | `text_layer` | `32/42` | `1` | `41` |
| `Invoice_VGIL2526ND1798.pdf` | `text_layer` | `32/42` | `1` | `37` |
| `Sales_2775 SANMAT.pdf` | `text_layer` | `29/42` | `0` | `37` |
| `Sales_2946.pdf` | `text_layer` | `30/42` | `0` | `35` |
| `SalesBill_GT_12399.PDF` | `text_layer` | `24/42` | `0` | `23` |
| `SalesBill_GT_12642.PDF` | `text_layer` | `24/42` | `0` | `17` |
| `SalesBill_GT_5776.PDF` | `text_layer` | `25/42` | `0` | `19` |

### Limitations

- **Scanned photo quality (`highlighted.pdf`)**: `highlighted.pdf` is a 2-page phone-photo PDF containing two different bills (Page 1: Green Gold Global Resources; Page 2: Honestfalcon Resources `2775`). Camera perspective distortion and low-contrast characters on Page 2 cause RapidOCR to misread the seller GSTIN (`24AAGCH8484E1ZF`) and total (`2,31,896.00`).
- **Party addresses**: Multi-line party addresses (`seller.address`, `billed_to.address`) are currently left `null` in the deterministic extractor.
- **Unseen layouts**: Invoices with non-standard multi-line headers or heavily skewed scans (> 15°) may fall back to `arithmetic_fallback` or emit warnings.
