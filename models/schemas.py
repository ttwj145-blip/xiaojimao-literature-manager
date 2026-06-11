from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class PaperMetadata(BaseModel):
    paper_id: str = ""
    original_filename: str = ""
    stored_filename: str = ""
    stored_path: str = ""
    title: str = ""
    authors: list[str] = Field(default_factory=list)
    first_author: str = ""
    year: str = ""
    journal: str = ""
    doi: str = ""
    abstract: str = ""
    keywords: list[str] = Field(default_factory=list)
    group_name: str = "未分组"
    import_time: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    processing_status: str = "pending"

    def authors_text(self) -> str:
        return "; ".join([a for a in self.authors if a])

    def keywords_text(self) -> str:
        return "; ".join([k for k in self.keywords if k])


class SectionBundle(BaseModel):
    full_text: str = ""
    pages: list[str] = Field(default_factory=list)
    abstract: str = ""
    introduction: str = ""
    methods: str = ""
    results: str = ""
    discussion: str = ""
    conclusion: str = ""
    references: str = ""

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "pages": self.pages,
            "abstract": self.abstract,
            "introduction": self.introduction,
            "methods": self.methods,
            "results": self.results,
            "discussion": self.discussion,
            "conclusion": self.conclusion,
            "references": self.references,
        }


class FigureRecord(BaseModel):
    figure_id: str
    paper_id: str
    figure_label: str = ""
    page_number: int = 0
    image_path: str = ""
    caption: str = ""
    llm_interpretation: str = ""


class ImportResult(BaseModel):
    paper_id: str
    stored_path: Path
    metadata: PaperMetadata


class LLMResult(BaseModel):
    prompt: str
    raw_response: str
    parsed_json: dict[str, Any] = Field(default_factory=dict)
