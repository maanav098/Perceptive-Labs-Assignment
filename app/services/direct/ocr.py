import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

from app.services.direct.models import PageData, WordToken

# Create the RapidOCR engine once at module level (not per request).
_OCR_ENGINE = RapidOCR()


def _remove_highlighter(img_bgr: np.ndarray) -> np.ndarray:
    """Whiten bright green/yellow highlighter ink while preserving dark text."""
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    # Green/yellow highlighter: hue in [20, 95], saturated, and bright (not dark ink)
    mask = (h >= 20) & (h <= 95) & (s >= 45) & (v >= 140)
    cleaned = img_bgr.copy()
    cleaned[mask] = (255, 255, 255)
    return cleaned


def _auto_deskew(img_bgr: np.ndarray) -> np.ndarray:
    """Deskew image if detected skew angle is > 1.0 degree (and < 15 degrees)."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 50:
        return img_bgr

    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = -(90 + angle)
    elif angle > 45:
        angle = 90 - angle
    else:
        angle = -angle

    if abs(angle) <= 1.0 or abs(angle) >= 15.0:
        return img_bgr

    h, w = img_bgr.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(
        img_bgr,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def preprocess_for_ocr(image_bytes: bytes) -> np.ndarray:
    """Decode PNG bytes and apply cheap OpenCV highlight removal + auto-deskew."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise ValueError("Failed to decode rendered page image for OCR.")
    img_bgr = _remove_highlighter(img_bgr)
    img_bgr = _auto_deskew(img_bgr)
    return img_bgr


def ocr_scanned_page(page: PageData, dpi: int = 200) -> list[WordToken]:
    """Run RapidOCR on a scanned PageData and convert line boxes to WordTokens."""
    if not page.image_bytes:
        return []

    img_bgr = preprocess_for_ocr(page.image_bytes)
    result, _ = _OCR_ENGINE(img_bgr)
    if not result:
        return []

    scale = 72.0 / float(dpi)
    tokens: list[WordToken] = []

    for line_idx, item in enumerate(result, start=1):
        box, text, score = item[0], str(item[1] or "").strip(), float(item[2])
        if score < 0.5 or not text:
            continue

        xs = [float(pt[0]) * scale for pt in box]
        ys = [float(pt[1]) * scale for pt in box]
        lx0, lx1 = min(xs), max(xs)
        ly0, ly1 = min(ys), max(ys)
        line_width = max(1.0, lx1 - lx0)
        total_len = max(1, len(text))

        cursor = 0
        for word_idx, word in enumerate(text.split(), start=1):
            start_pos = text.find(word, cursor)
            if start_pos < 0:
                start_pos = cursor
            end_pos = start_pos + len(word)
            cursor = end_pos

            wx0 = lx0 + (start_pos / total_len) * line_width
            wx1 = lx0 + (end_pos / total_len) * line_width

            tokens.append(
                WordToken(
                    text=word,
                    x0=round(wx0, 2),
                    y0=round(ly0, 2),
                    x1=round(wx1, 2),
                    y1=round(ly1, 2),
                    page=page.page_num,
                    block_no=1,
                    line_no=line_idx,
                    word_no=word_idx,
                )
            )

    return tokens
