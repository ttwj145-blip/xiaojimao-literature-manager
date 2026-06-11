from __future__ import annotations

import fitz
import pdfplumber

from models.schemas import SectionBundle
from utils.logging_utils import log_step


def extract_pages_with_pymupdf(pdf_path: str) -> list[str]:
    pages: list[str] = []
    with fitz.open(pdf_path) as doc:
        for page in doc:
            pages.append(page.get_text("text") or "")
    return pages


def extract_pages_with_pdfplumber(pdf_path: str) -> list[str]:
    pages: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text() or "")
    return pages


def extract_pdf_text(pdf_path: str, paper_id: str = "") -> SectionBundle:
    try:
        pages = extract_pages_with_pymupdf(pdf_path)
    except Exception as exc:
        log_step(paper_id, "text_extract_pymupdf", "warning", str(exc))
        pages = []

    if not any(page.strip() for page in pages):
        try:
            pages = extract_pages_with_pdfplumber(pdf_path)
        except Exception as exc:
            log_step(paper_id, "text_extract_pdfplumber", "error", str(exc))
            pages = []

    full_text = "\n\n".join(page.strip() for page in pages if page.strip())
    return SectionBundle(full_text=full_text, pages=pages)
