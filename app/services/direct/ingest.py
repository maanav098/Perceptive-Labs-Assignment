from typing import Optional

import pymupdf

from app.core.config import Settings, get_settings
from app.services.direct.models import PageData, WordToken


def ingest_pdf(
    pdf_bytes: bytes,
    settings: Optional[Settings] = None,
) -> list[PageData]:
    """Read PDF bytes into per-page WordTokens (or rendered PNG bytes if scanned).

    Digital pages (with native text >= SCANNED_TEXT_THRESHOLD) are never rendered.
    """
    cfg = settings or get_settings()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    pages: list[PageData] = []

    try:
        for idx, page in enumerate(doc, start=1):
            rect = page.rect
            native_text = page.get_text("text") or ""
            raw_words = page.get_text("words") or []

            is_scanned = (
                len(native_text.strip()) < cfg.SCANNED_TEXT_THRESHOLD or not raw_words
            )

            if is_scanned:
                pix = page.get_pixmap(dpi=cfg.OCR_DPI)
                pages.append(
                    PageData(
                        page_num=idx,
                        width=float(rect.width),
                        height=float(rect.height),
                        native_text=native_text,
                        words=[],
                        is_scanned=True,
                        image_bytes=pix.tobytes("png"),
                    )
                )
            else:
                tokens: list[WordToken] = []
                for w in raw_words:
                    x0, y0, x1, y1, text, block_no, line_no, word_no = w[:8]
                    word_str = str(text).strip()
                    if word_str:
                        tokens.append(
                            WordToken(
                                text=word_str,
                                x0=round(float(x0), 2),
                                y0=round(float(y0), 2),
                                x1=round(float(x1), 2),
                                y1=round(float(y1), 2),
                                page=idx,
                                block_no=int(block_no),
                                line_no=int(line_no),
                                word_no=int(word_no),
                            )
                        )
                pages.append(
                    PageData(
                        page_num=idx,
                        width=float(rect.width),
                        height=float(rect.height),
                        native_text=native_text,
                        words=tokens,
                        is_scanned=False,
                        image_bytes=None,
                    )
                )
    finally:
        doc.close()

    return pages
