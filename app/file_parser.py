import io
from pathlib import Path

from PyPDF2 import PdfReader
from docx import Document


class UnsupportedFormatError(ValueError):
    pass


class EmptyContentError(ValueError):
    pass


def parse_file(file_bytes: bytes, filename: str) -> str:
    ext = Path(filename).suffix.lower()

    if ext == ".pdf":
        text = _parse_pdf(file_bytes)
    elif ext == ".txt":
        text = _parse_text(file_bytes)
    elif ext == ".docx":
        text = _parse_docx(file_bytes)
    else:
        raise UnsupportedFormatError(
            f"不支持的文件格式: {ext}。当前支持 PDF / Word / TXT。"
        )

    text = text.strip()
    if len(text) < 10:
        raise EmptyContentError("文件内容为空或过短，请上传清晰可读的合同文件。")

    return text


def _parse_pdf(file_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(file_bytes))
    parts = []
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            parts.append(page_text)
    return "\n".join(parts)


def _parse_docx(file_bytes: bytes) -> str:
    doc = Document(io.BytesIO(file_bytes))
    parts = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _parse_text(file_bytes: bytes) -> str:
    return file_bytes.decode("utf-8", errors="ignore")
