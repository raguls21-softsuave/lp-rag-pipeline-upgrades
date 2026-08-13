import fitz  # PyMuPDF

class FileProcessor:
    
    def __init__(self):
        pass

    def extract_text_from_pdf(self ,file_path: str) -> str:
        doc = fitz.open(file_path)
        full_text = ""

        for page in doc:
            text = page.get_text()
            full_text += text + "\n"

        return full_text