from dataclasses import dataclass, field
from typing import Optional


@dataclass(slots=True)
class WordToken:
    """A single extracted word with bounding box coordinates (in PDF points)."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page: int
    block_no: int = 0
    line_no: int = 0
    word_no: int = 0


@dataclass
class PageData:
    """Ingested representation of a single PDF page."""

    page_num: int
    width: float
    height: float
    native_text: str
    words: list[WordToken] = field(default_factory=list)
    is_scanned: bool = False
    image_bytes: Optional[bytes] = None
