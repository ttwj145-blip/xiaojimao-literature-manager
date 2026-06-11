from __future__ import annotations

import re
from pathlib import Path

import fitz
import requests

from llm.client import LLMClient
from llm.prompts import metadata_prompt
from models.schemas import PaperMetadata
from utils.text_utils import compact_text, extract_doi, extract_year


def _clean_pdf_metadata_value(value: str | None) -> str:
    if not value:
        return ""
    return value.replace("\x00", " ").strip()


def extract_pdf_internal_metadata(pdf_path: Path) -> dict[str, str]:
    try:
        with fitz.open(pdf_path) as doc:
            meta = doc.metadata or {}
        return {key: _clean_pdf_metadata_value(value) for key, value in meta.items()}
    except Exception:
        return {}


def infer_title_from_first_page(first_page_text: str) -> str:
    lines = [line.strip() for line in first_page_text.splitlines() if line.strip()]
    candidates = [line for line in lines[:20] if len(line) > 20 and not line.lower().startswith(("abstract", "doi"))]
    return candidates[0] if candidates else ""


def infer_authors_from_first_page(first_page_text: str) -> list[str]:
    lines = [line.strip() for line in first_page_text.splitlines() if line.strip()]
    for line in lines[1:12]:
        if re.search(r",| and |;|\d", line) and not re.search(r"abstract|doi|keywords", line, re.I):
            cleaned = re.sub(r"\d+", "", line)
            parts = re.split(r",|;|\band\b", cleaned)
            authors = [p.strip(" *†‡") for p in parts if 2 <= len(p.strip()) <= 80]
            if authors:
                return authors
    return []


def query_crossref(doi: str) -> dict:
    if not doi:
        return {}
    try:
        response = requests.get(f"https://api.crossref.org/works/{doi}", timeout=10)
        if response.status_code != 200:
            return {}
        data = response.json().get("message", {})
        authors = []
        for author in data.get("author", []):
            name = " ".join(part for part in [author.get("given"), author.get("family")] if part)
            if name:
                authors.append(name)
        year_parts = (
            data.get("published-print", {}).get("date-parts")
            or data.get("published-online", {}).get("date-parts")
            or data.get("issued", {}).get("date-parts")
            or []
        )
        year = str(year_parts[0][0]) if year_parts and year_parts[0] else ""
        return {
            "title": (data.get("title") or [""])[0],
            "authors": authors,
            "first_author": authors[0].split()[-1] if authors else "",
            "year": year,
            "journal": (data.get("container-title") or [""])[0],
            "doi": data.get("DOI", doi),
            "abstract": re.sub(r"<[^>]+>", "", data.get("abstract", "")),
        }
    except Exception:
        return {}


def extract_basic_metadata(
    pdf_path: Path,
    original_filename: str,
    first_page_text: str,
    allow_llm: bool = True,
) -> PaperMetadata:
    internal = extract_pdf_internal_metadata(pdf_path)
    first_page = first_page_text or ""
    doi = extract_doi(first_page) or extract_doi(" ".join(internal.values()))
    crossref = query_crossref(doi) if doi else {}

    title = crossref.get("title") or internal.get("title") or infer_title_from_first_page(first_page)
    authors = crossref.get("authors") or []
    if not authors:
        author_text = internal.get("author") or ""
        authors = [a.strip() for a in re.split(r",|;|\band\b", author_text) if a.strip()]
    if not authors:
        authors = infer_authors_from_first_page(first_page)

    year = crossref.get("year") or extract_year(internal.get("creationDate", "")) or extract_year(first_page)
    journal = crossref.get("journal") or internal.get("subject") or ""
    abstract = crossref.get("abstract") or ""

    metadata = PaperMetadata(
        original_filename=original_filename,
        title=title or "",
        authors=authors,
        first_author=crossref.get("first_author") or (authors[0].split()[-1] if authors else ""),
        year=year or "",
        journal=journal or "",
        doi=doi or crossref.get("doi", ""),
        abstract=abstract or "",
    )

    needs_llm = allow_llm and (not metadata.title or not metadata.first_author or not metadata.year)
    if needs_llm:
        result = LLMClient().complete_json(metadata_prompt(compact_text(first_page, 8000)))
        data = result.parsed_json
        if data:
            metadata.title = metadata.title or data.get("title", "")
            raw_authors = data.get("authors", [])
            if not metadata.authors and isinstance(raw_authors, list):
                metadata.authors = [str(a) for a in raw_authors]
            metadata.first_author = metadata.first_author or data.get("first_author", "")
            metadata.year = metadata.year or str(data.get("year", ""))
            metadata.journal = metadata.journal or data.get("journal", "")
            metadata.doi = metadata.doi or data.get("doi", "")
            metadata.abstract = metadata.abstract or data.get("abstract", "")
            raw_keywords = data.get("keywords", [])
            if isinstance(raw_keywords, list):
                metadata.keywords = [str(k) for k in raw_keywords]

    return metadata
