import csv
import sys
from pathlib import Path

# Ensure project root is on sys.path when executed directly
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.direct import extract_invoice


def _count_filled_fields(data_dict: dict) -> tuple[int, int]:
    """Count non-empty leaf fields in InvoiceData for summary reporting."""
    filled = 0
    total = 0

    def _walk(obj: object) -> None:
        nonlocal filled, total
        if isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            total += 1
            if len(obj) > 0:
                filled += 1
        else:
            total += 1
            if obj is not None and obj != "":
                filled += 1

    _walk(data_dict)
    return filled, total


def main() -> None:
    sample_dir = ROOT / "sample_pdfs"
    out_dir = ROOT / "outputs" / "direct"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_csv = ROOT / "outputs" / "direct_summary.csv"

    pdf_files = sorted(
        p for p in sample_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"
    )

    rows: list[dict[str, object]] = []
    for pdf_path in pdf_files:
        res = extract_invoice(pdf_path.read_bytes(), filename=pdf_path.name)
        json_path = out_dir / f"{pdf_path.name}.json"
        json_path.write_text(res.model_dump_json(indent=2), encoding="utf-8")

        filled, total = _count_filled_fields(res.data.model_dump())
        rows.append(
            {
                "file": pdf_path.name,
                "text_source": res.text_source or "",
                "fields_filled": f"{filled}/{total}",
                "warnings_count": len(res.warnings),
                "time_ms": res.processing_time_ms or 0,
            }
        )

    with summary_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["file", "text_source", "fields_filled", "warnings_count", "time_ms"],
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"{'File':<35} {'Source':<12} {'Fields':<10} {'Warnings':<10} {'Time (ms)':<10}")
    print("-" * 80)
    for r in rows:
        print(
            f"{r['file']:<35} {r['text_source']:<12} {r['fields_filled']:<10} {r['warnings_count']:<10} {r['time_ms']:<10}"
        )


if __name__ == "__main__":
    main()
