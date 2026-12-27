"""
Document Loader
Extracts plain text from PDF, DOCX and TXT files.
"""
from pathlib import Path
from typing import List

SUPPORTED_FORMATS = [".pdf", ".docx", ".txt"]


def load_document(file_path: str) -> List[str]:
    """
    Return the text of a document, one string per page (PDF) or one string
    for the whole file (DOCX, TXT).

    Raises:
        ValueError: If the file format is not supported
    """
    path = Path(file_path)
    file_extension = path.suffix.lower()

    if file_extension not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported file format: {file_extension}. Supported formats: {SUPPORTED_FORMATS}")

    if file_extension == ".pdf":
        from pypdf import PdfReader
        return [page.extract_text() or "" for page in PdfReader(str(path)).pages]

    if file_extension == ".docx":
        import docx2txt
        return [docx2txt.process(str(path)) or ""]

    return [path.read_text(encoding="utf-8", errors="replace")]


def get_document_content(file_path: str) -> str:
    """Return the full text content of a document."""
    return "\n\n".join(load_document(file_path))
