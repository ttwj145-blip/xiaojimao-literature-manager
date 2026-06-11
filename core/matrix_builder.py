from __future__ import annotations

import json
from typing import Any

import pandas as pd

from database.db import execute, fetch_all, fetch_one
from llm.client import LLMClient, safe_json_list
from llm.prompts import matrix_prompt
from utils.logging_utils import log_step
from utils.text_utils import compact_text


MATRIX_COLUMNS = [
    "paper_id",
    "title",
    "title_cn",
    "first_author",
    "year",
    "journal",
    "doi",
    "group_name",
    "research_field",
    "research_question",
    "principle",
    "method_type",
    "sample_type",
    "data_type",
    "model_system",
    "key_methods",
    "main_findings",
    "innovation",
    "borrowable_insights",
    "limitations",
    "future_directions",
    "keywords_cn",
    "reading_priority",
    "relevance_score",
    "notes",
    "tags",
]


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _load_summary(paper_id: str) -> dict[str, Any]:
    row = fetch_one("SELECT summary_json FROM summaries WHERE paper_id = ?", (paper_id,))
    if not row or not row.get("summary_json"):
        return {}
    try:
        return json.loads(row["summary_json"])
    except json.JSONDecodeError:
        return {}


def _load_text(paper_id: str) -> str:
    row = fetch_one("SELECT full_text_path FROM sections WHERE paper_id = ?", (paper_id,))
    if not row or not row.get("full_text_path"):
        return ""
    try:
        return open(row["full_text_path"], "r", encoding="utf-8").read()
    except OSError:
        return ""


def build_matrix_for_paper(paper_id: str, enable_llm: bool = True) -> dict[str, Any]:
    paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
    if not paper:
        raise ValueError(f"Paper not found: {paper_id}")

    summary = _load_summary(paper_id)
    text = _load_text(paper_id)
    llm_data: dict[str, Any] = {}
    if enable_llm:
        try:
            result = LLMClient().complete_json(matrix_prompt(paper, summary, compact_text(text, 18000)))
            llm_data = result.parsed_json or {}
            if "error" in llm_data or "raw_response" in llm_data:
                llm_data = {}
        except Exception as exc:
            log_step(paper_id, "matrix_llm", "warning", str(exc))

    row = {
        "paper_id": paper_id,
        "title": paper.get("title", ""),
        "title_cn": summary.get("title_cn", ""),
        "first_author": paper.get("first_author", ""),
        "year": paper.get("year", ""),
        "journal": paper.get("journal", ""),
        "doi": paper.get("doi", ""),
        "group_name": paper.get("group_name", "") or "未分组",
        "research_field": llm_data.get("research_field", ""),
        "research_question": llm_data.get("research_question", summary.get("research_question", "")),
        "principle": llm_data.get("principle", summary.get("hypothesis", "")),
        "method_type": llm_data.get("method_type", ""),
        "sample_type": llm_data.get("sample_type", ""),
        "data_type": llm_data.get("data_type", ""),
        "model_system": llm_data.get("model_system", ""),
        "key_methods": llm_data.get("key_methods", summary.get("methods", "")),
        "main_findings": safe_json_list(llm_data.get("main_findings", summary.get("main_results", []))),
        "innovation": llm_data.get("innovation", summary.get("innovation", "")),
        "borrowable_insights": llm_data.get("borrowable_insights", ""),
        "limitations": safe_json_list(llm_data.get("limitations", summary.get("limitations", []))),
        "future_directions": safe_json_list(llm_data.get("future_directions", summary.get("future_directions", []))),
        "keywords_cn": safe_json_list(llm_data.get("keywords_cn", summary.get("keywords_cn", []))),
        "reading_priority": llm_data.get("reading_priority", ""),
        "relevance_score": _to_float(llm_data.get("relevance_score")),
        "notes": "",
        "tags": safe_json_list(llm_data.get("tags", [])),
    }
    existing = fetch_one(
        "SELECT notes, tags, reading_priority, relevance_score, principle, borrowable_insights FROM matrix WHERE paper_id = ?",
        (paper_id,),
    )
    if existing:
        row["principle"] = existing.get("principle", "") or row["principle"]
        row["borrowable_insights"] = existing.get("borrowable_insights", "") or row["borrowable_insights"]
        row["notes"] = existing.get("notes", "") or row["notes"]
        row["tags"] = existing.get("tags", "") or row["tags"]
        row["reading_priority"] = existing.get("reading_priority", "") or row["reading_priority"]
        row["relevance_score"] = existing.get("relevance_score", 0) or row["relevance_score"]

    placeholders = ", ".join(["?"] * len(MATRIX_COLUMNS))
    update_clause = ", ".join([f"{col} = excluded.{col}" for col in MATRIX_COLUMNS if col != "paper_id"])
    execute(
        f"""
        INSERT INTO matrix ({", ".join(MATRIX_COLUMNS)})
        VALUES ({placeholders})
        ON CONFLICT(paper_id) DO UPDATE SET {update_clause}, updated_at = CURRENT_TIMESTAMP
        """,
        tuple(row.get(col) for col in MATRIX_COLUMNS),
    )
    return row


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except Exception:
        pass
    return str(value).strip() == ""


def _candidate_matrix_values(paper: dict[str, Any], summary: dict[str, Any], llm_data: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": paper.get("title", ""),
        "title_cn": summary.get("title_cn", ""),
        "first_author": paper.get("first_author", ""),
        "year": paper.get("year", ""),
        "journal": paper.get("journal", ""),
        "doi": paper.get("doi", ""),
        "group_name": paper.get("group_name", "") or "未分组",
        "research_field": llm_data.get("research_field", ""),
        "research_question": llm_data.get("research_question", summary.get("research_question", "")),
        "principle": llm_data.get("principle", summary.get("hypothesis", "")),
        "method_type": llm_data.get("method_type", ""),
        "sample_type": llm_data.get("sample_type", ""),
        "data_type": llm_data.get("data_type", ""),
        "model_system": llm_data.get("model_system", ""),
        "key_methods": llm_data.get("key_methods", summary.get("methods", "")),
        "main_findings": safe_json_list(llm_data.get("main_findings", summary.get("main_results", []))),
        "innovation": llm_data.get("innovation", summary.get("innovation", "")),
        "borrowable_insights": llm_data.get("borrowable_insights", ""),
        "limitations": safe_json_list(llm_data.get("limitations", summary.get("limitations", []))),
        "future_directions": safe_json_list(llm_data.get("future_directions", summary.get("future_directions", []))),
        "keywords_cn": safe_json_list(llm_data.get("keywords_cn", summary.get("keywords_cn", []))),
        "reading_priority": llm_data.get("reading_priority", ""),
        "relevance_score": _to_float(llm_data.get("relevance_score")),
        "tags": safe_json_list(llm_data.get("tags", [])),
    }


def fill_blank_matrix_for_paper(paper_id: str, enable_llm: bool = True) -> dict[str, Any]:
    paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
    if not paper:
        raise ValueError(f"Paper not found: {paper_id}")

    summary = _load_summary(paper_id)
    text = _load_text(paper_id)
    existing = fetch_one(f"SELECT {', '.join(MATRIX_COLUMNS)} FROM matrix WHERE paper_id = ?", (paper_id,)) or {}

    llm_data: dict[str, Any] = {}
    if enable_llm:
        try:
            result = LLMClient().complete_json(matrix_prompt(paper, summary, compact_text(text, 18000)))
            llm_data = result.parsed_json or {}
            if "error" in llm_data or "raw_response" in llm_data:
                llm_data = {}
        except Exception as exc:
            log_step(paper_id, "matrix_fill_llm", "warning", str(exc))

    candidates = _candidate_matrix_values(paper, summary, llm_data)
    row: dict[str, Any] = {col: existing.get(col, "") for col in MATRIX_COLUMNS}
    row["paper_id"] = paper_id

    manual_cols = {"notes"}
    changed = 0
    for col in MATRIX_COLUMNS:
        if col in {"paper_id"} | manual_cols:
            continue
        current = row.get(col)
        if _is_blank(current) or (col == "relevance_score" and not current):
            candidate = candidates.get(col, "")
            if not _is_blank(candidate) and not (col == "relevance_score" and float(candidate or 0) == 0):
                row[col] = candidate
                changed += 1

    placeholders = ", ".join(["?"] * len(MATRIX_COLUMNS))
    update_clause = ", ".join([f"{col} = excluded.{col}" for col in MATRIX_COLUMNS if col != "paper_id"])
    execute(
        f"""
        INSERT INTO matrix ({", ".join(MATRIX_COLUMNS)})
        VALUES ({placeholders})
        ON CONFLICT(paper_id) DO UPDATE SET {update_clause}, updated_at = CURRENT_TIMESTAMP
        """,
        tuple(row.get(col) for col in MATRIX_COLUMNS),
    )
    log_step(paper_id, "matrix_fill", "success", f"Filled {changed} blank matrix fields")
    row["_filled_fields"] = changed
    return row


def fill_blank_matrix(paper_ids: list[str], enable_llm: bool = True) -> pd.DataFrame:
    rows = []
    for paper_id in paper_ids:
        try:
            rows.append(fill_blank_matrix_for_paper(str(paper_id), enable_llm=enable_llm))
        except Exception as exc:
            log_step(str(paper_id), "matrix_fill", "error", str(exc))
    return pd.DataFrame(rows)


def build_matrix(enable_llm: bool = False) -> pd.DataFrame:
    papers = fetch_all("SELECT paper_id FROM papers ORDER BY import_time DESC")
    rows = []
    for paper in papers:
        paper_id = paper["paper_id"]
        try:
            rows.append(build_matrix_for_paper(paper_id, enable_llm=enable_llm))
        except Exception as exc:
            log_step(paper_id, "matrix", "error", str(exc))
    return pd.DataFrame(rows, columns=MATRIX_COLUMNS)


def load_matrix_df() -> pd.DataFrame:
    rows = fetch_all(f"SELECT {', '.join(MATRIX_COLUMNS)} FROM matrix ORDER BY year DESC, first_author ASC")
    return pd.DataFrame(rows, columns=MATRIX_COLUMNS)


def update_editable_fields(
    paper_id: str,
    notes: str,
    tags: str,
    reading_priority: str,
    relevance_score: float,
    principle: str | None = None,
    borrowable_insights: str | None = None,
) -> None:
    execute(
        """
        UPDATE matrix
        SET notes = ?,
            tags = ?,
            reading_priority = ?,
            relevance_score = ?,
            principle = COALESCE(?, principle),
            borrowable_insights = COALESCE(?, borrowable_insights),
            updated_at = CURRENT_TIMESTAMP
        WHERE paper_id = ?
        """,
        (notes, tags, reading_priority, relevance_score, principle, borrowable_insights, paper_id),
    )
