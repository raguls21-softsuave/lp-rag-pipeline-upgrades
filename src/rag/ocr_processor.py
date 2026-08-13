import fitz
import io
from typing import Tuple, Optional

try:
    import pytesseract
    from PIL import Image
    PytesseractAvailable = True
except Exception:
    pytesseract = None
    Image = None
    PytesseractAvailable = False


class OCRProcessor:
    def __init__(self, tesseract_cmd: Optional[str] = None):
        if tesseract_cmd and PytesseractAvailable:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    def page_needs_ocr(self, page: fitz.Page, threshold_chars: int = 50) -> bool:
        text = page.get_text() or ""
        return len(text.strip()) < threshold_chars

    def ocr_page(self, page: fitz.Page) -> str:
        """Render page and run OCR. Returns extracted text."""
        if not PytesseractAvailable:
            return ""
        pix = page.get_pixmap(dpi=300)
        img_bytes = pix.tobytes("png")
        img = Image.open(io.BytesIO(img_bytes))
        text = pytesseract.image_to_string(img)
        return text

    def extract_text_with_ocr_if_needed(self, file_path: str, force_ocr: bool = False) -> Tuple[str, dict]:
        """Returns full_text and per-page metadata {page: {ocr_done:bool, text:str}}"""
        doc = fitz.open(file_path)
        full_text = ""
        metadata = {}
        for i, page in enumerate(doc):
            page_text = page.get_text() or ""
            need_ocr = force_ocr or self.page_needs_ocr(page)
            ocr_text = ""
            if need_ocr and PytesseractAvailable:
                ocr_text = self.ocr_page(page)
                final_text = (page_text + "\n" + ocr_text).strip()
            else:
                final_text = page_text
            full_text += final_text + "\n"
            metadata[i] = {"ocr_done": bool(need_ocr and ocr_text), "text": final_text}
        return full_text, metadata
