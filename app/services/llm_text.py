import hashlib
import json
from pathlib import Path

from app.services.direct.ingest import ingest_pdf
from app.services.direct.ocr import ocr_scanned_page

CACHE_DIR = Path("outputs/ocr_cache")


def words_to_text(words, y_tol: float = 0.6) -> str:
    """Words ko visual rows me jodta hai (same row ke words ek line me)."""
    if not words:
        return ""
    ws = sorted(words, key=lambda w: ((w.y0 + w.y1) / 2, w.x0))
    rows, cur, cur_y = [], [], None
    for w in ws:
        yc = (w.y0 + w.y1) / 2
        h = max(1.0, w.y1 - w.y0)
        if cur_y is None or abs(yc - cur_y) <= h * y_tol:
            cur.append(w)
            cur_y = yc if cur_y is None else (cur_y * (len(cur) - 1) + yc) / len(cur)
        else:
            rows.append(cur)
            cur, cur_y = [w], yc
    rows.append(cur)
    return "\n".join("  ".join(w.text for w in sorted(r, key=lambda w: w.x0)) for r in rows)


def get_invoice_text(pdf_bytes: bytes) -> tuple[str, str]:
    """PDF ka text aur source return karta hai. Source: 'text_layer' ya 'ocr'."""
    key = hashlib.sha1(pdf_bytes).hexdigest()
    cache_file = CACHE_DIR / f"{key}.json"
    if cache_file.exists():
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        return cached["text"], cached["source"]

    pages = ingest_pdf(pdf_bytes)
    parts, used_ocr = [], False
    for page in pages:
        if page.is_scanned:
            used_ocr = True
            words = ocr_scanned_page(page)
        else:
            words = page.words
        parts.append(words_to_text(words))

    text = "\n\n".join(parts).strip()
    source = "ocr" if used_ocr else "text_layer"

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps({"text": text, "source": source}), encoding="utf-8")
    return text, source