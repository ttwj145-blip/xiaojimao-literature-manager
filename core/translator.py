from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from config.settings import get_settings
from database.db import fetch_one
from llm.client import LLMClient
from utils.text_utils import find_json_object


ProgressCallback = Callable[[int, int, str], None]
CancelChecker = Callable[[], bool]


def translation_paths(paper_id: str) -> tuple[Path, Path]:
    settings = get_settings()
    settings.translations_dir.mkdir(parents=True, exist_ok=True)
    return settings.translations_dir / f"{paper_id}.json", settings.translations_dir / f"{paper_id}.txt"


def load_translation(paper_id: str) -> dict:
    json_path, txt_path = translation_paths(paper_id)
    if json_path.exists():
        try:
            return json.loads(json_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    if txt_path.exists():
        return {"translation_text": txt_path.read_text(encoding="utf-8")}
    return {}


def _load_full_text(paper_id: str) -> str:
    row = fetch_one("SELECT full_text_path FROM sections WHERE paper_id = ?", (paper_id,))
    if not row or not row.get("full_text_path"):
        return ""
    path = Path(row["full_text_path"])
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore")


SECTION_LABELS = {
    "abstract": "摘要",
    "introduction": "引言",
    "methods": "方法",
    "results": "结果",
    "results_discussion": "结果与讨论",
    "discussion": "讨论",
    "conclusion": "结论",
    "references": "参考文献",
    "full_text": "全文",
}


SECTION_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("abstract", "摘要", re.compile(r"^\s*(?:graphical\s+)?abstract\b\s*[:：.\-]?\s*(.*)$", re.I)),
    ("introduction", "引言", re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?introduction\b\s*[:：.\-]?\s*(.*)$", re.I)),
    ("results_discussion", "结果与讨论", re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?results?\s+(?:and|&)\s+discussion\b\s*[:：.\-]?\s*(.*)$", re.I)),
    ("results", "结果", re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?results?\b\s*[:：.\-]?\s*(.*)$", re.I)),
    ("discussion", "讨论", re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?discussion\b\s*[:：.\-]?\s*(.*)$", re.I)),
    ("methods", "方法", re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:materials?\s+and\s+methods?|methods?|methodology|experimental\s+(?:section|procedures|details)|experiments?)\b\s*[:：.\-]?\s*(.*)$", re.I)),
    ("conclusion", "结论", re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?conclusions?\b\s*[:：.\-]?\s*(.*)$", re.I)),
    ("references", "参考文献", re.compile(r"^\s*(?:references|bibliography)\b\s*[:：.\-]?\s*(.*)$", re.I)),
]


def _split_full_text_into_sections(full_text: str) -> list[dict[str, str]]:
    text = (full_text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    if not text.strip():
        return []

    found: list[dict[str, Any]] = []
    cursor = 0
    for raw_line in text.splitlines(keepends=True):
        line_start = cursor
        line_end = cursor + len(raw_line)
        cursor = line_end
        line = raw_line.strip()
        if not line:
            continue
        # Long ordinary paragraphs can start with words like "results"; keep heading matches concise.
        if len(line) > 220 and not re.match(r"^\s*abstract\b", line, flags=re.I):
            continue
        for key, label, pattern in SECTION_PATTERNS:
            match = pattern.match(line)
            if not match:
                continue
            rest = (match.group(1) or "").strip()
            heading_text = line[: len(line) - len(rest)].strip() if rest else line
            content_start = line_start + raw_line.find(rest) if rest else line_end
            if found and found[-1]["key"] == key and line_start - int(found[-1]["start"]) < 250:
                break
            found.append(
                {
                    "key": key,
                    "label": label,
                    "start": content_start,
                    "heading_start": line_start,
                    "heading": heading_text,
                }
            )
            break

    if not found:
        return []

    # Drop front matter by starting at Abstract/Introduction when available.
    first_relevant = 0
    for index, item in enumerate(found):
        if item["key"] in {"abstract", "introduction"}:
            first_relevant = index
            break
    found = found[first_relevant:]

    filtered: list[dict[str, Any]] = []
    seen_non_reference: set[str] = set()
    for index, item in enumerate(found):
        key = str(item["key"])
        if key == "references":
            # Publisher footers and "reference" notes can appear before Results/Conclusion;
            # keep only a references heading that is truly terminal.
            if any(str(later["key"]) != "references" for later in found[index + 1 :]):
                continue
            if filtered and filtered[-1]["key"] == "references":
                filtered[-1] = item
            else:
                filtered.append(item)
            continue
        if key in seen_non_reference:
            continue
        seen_non_reference.add(key)
        filtered.append(item)
    found = filtered

    sections: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(found):
        next_start = int(found[index + 1]["heading_start"]) if index + 1 < len(found) else len(text)
        body = text[int(item["start"]) : next_start].strip()
        body = re.sub(r"\n{3,}", "\n\n", body)
        fingerprint = re.sub(r"\s+", " ", body[:1600]).strip().lower()
        if len(body) < 40 or not fingerprint or fingerprint in seen:
            continue
        seen.add(fingerprint)
        sections.append({"key": str(item["key"]), "label": str(item["label"]), "text": body})
    return sections


def _is_probable_source_subheading(text: str) -> bool:
    value = re.sub(r"\s+", " ", str(text or "").strip(" \t:：-—–.。")).strip()
    if len(value) < 3 or len(value) > 180:
        return False
    if not re.search(r"[A-Za-z\u4e00-\u9fff]", value):
        return False
    if not re.search(r"[\u4e00-\u9fff]", value):
        first_word = re.match(r"[A-Za-z]+", value)
        if first_word and first_word.group(0)[:1].islower():
            return False
    if re.search(r"[.!?]\s*$", value) and len(value.split()) > 10:
        return False
    return True


def _is_valid_subsection_number(number: str) -> bool:
    parts = str(number or "").split(".")
    if len(parts) < 2 or len(parts) > 4:
        return False
    try:
        values = [int(part) for part in parts]
    except ValueError:
        return False
    if values[0] < 1 or values[0] > 9:
        return False
    return all(1 <= value <= 30 for value in values[1:])


def _numbered_subheadings(text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor = 0
    for raw_line in str(text or "").splitlines(keepends=True):
        rows.append({"line": raw_line.strip(), "start": cursor, "end": cursor + len(raw_line)})
        cursor += len(raw_line)

    found: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        line = re.sub(r"^\s*#{1,4}\s*", "", str(row["line"])).strip()
        if not line or len(line) > 220:
            continue

        inline = re.match(r"^(\d+\.\d+(?:\.\d+)*)[.)]?\s*[:：\-–—.]?\s*(.+?)\s*$", line)
        if inline:
            number = inline.group(1).strip()
            heading = inline.group(2).strip()
            if _is_valid_subsection_number(number) and _is_probable_source_subheading(heading) and (not found or found[-1]["number"] != number):
                found.append(
                    {
                        "number": number,
                        "heading": heading,
                        "heading_start": int(row["start"]),
                        "start": int(row["end"]),
                    }
                )
            continue

        standalone = re.match(r"^(\d+\.\d+(?:\.\d+)*)[.)]?\s*$", line)
        if not standalone:
            continue
        number = standalone.group(1).strip()
        if not _is_valid_subsection_number(number):
            continue
        next_row: dict[str, Any] | None = None
        for later in rows[index + 1 : index + 5]:
            later_line = re.sub(r"^\s*#{1,4}\s*", "", str(later["line"])).strip()
            if later_line:
                next_row = {**later, "line": later_line}
                break
        if not next_row:
            continue
        heading = str(next_row["line"]).strip()
        if _is_probable_source_subheading(heading) and (not found or found[-1]["number"] != number):
            found.append(
                {
                    "number": number,
                    "heading": heading,
                    "heading_start": int(row["start"]),
                    "start": int(next_row["end"]),
                }
            )
    return found


def _expand_numbered_source_sections(sections: list[dict[str, str]]) -> list[dict[str, str]]:
    expanded: list[dict[str, str]] = []
    for section in sections:
        text = str(section.get("text") or "").strip()
        headings = _numbered_subheadings(text)
        if not headings:
            expanded.append(section)
            continue

        parent_key = str(section.get("key") or "section")
        parent_label = str(section.get("label") or "章节")
        preface = text[: int(headings[0]["heading_start"])].strip()
        if len(preface) >= 160:
            expanded.append({"key": f"{parent_key}_overview", "label": f"{parent_label}：概览", "text": preface})

        for index, item in enumerate(headings):
            next_start = int(headings[index + 1]["heading_start"]) if index + 1 < len(headings) else len(text)
            body = text[int(item["start"]) : next_start].strip()
            if len(body) < 80:
                continue
            number_key = re.sub(r"\W+", "_", str(item["number"])).strip("_")
            expanded.append(
                {
                    "key": f"{parent_key}_{number_key}",
                    "label": f"{item['number']} {item['heading']}",
                    "text": body,
                }
            )
    return expanded


def _load_section_texts(paper_id: str) -> list[dict[str, str]]:
    row = fetch_one(
        """
        SELECT abstract, introduction, methods, results, discussion, conclusion, references_text, sections_json_path, full_text_path
        FROM sections
        WHERE paper_id = ?
        """,
        (paper_id,),
    )
    sections: list[dict[str, str]] = []
    full_text = _load_full_text(paper_id)
    heuristic_sections = _split_full_text_into_sections(full_text)
    if row:
        source: dict[str, Any] = {}
        sections_json_path = Path(str(row.get("sections_json_path") or ""))
        if sections_json_path.exists():
            try:
                loaded = json.loads(sections_json_path.read_text(encoding="utf-8"))
                source = loaded if isinstance(loaded, dict) else {}
            except Exception:
                source = {}
        key_map = [
            ("abstract", "abstract"),
            ("introduction", "introduction"),
            ("methods", "methods"),
            ("results", "results"),
            ("discussion", "discussion"),
            ("conclusion", "conclusion"),
            ("references", "references"),
        ]
        seen_texts: set[str] = set()
        for key, source_key in key_map:
            db_column = "references_text" if key == "references" else key
            text = str(source.get(source_key) or row.get(db_column) or "")
            text = re.sub(r"\n{3,}", "\n\n", text).strip()
            fingerprint = re.sub(r"\s+", " ", text[:2000]).strip().lower()
            if len(text) >= 30 and fingerprint and fingerprint not in seen_texts:
                sections.append({"key": key, "label": SECTION_LABELS[key], "text": text})
                seen_texts.add(fingerprint)
    heuristic_sections = _expand_numbered_source_sections(heuristic_sections)
    sections = _expand_numbered_source_sections(sections)
    if len(heuristic_sections) >= 2 and len(heuristic_sections) > len(sections):
        return heuristic_sections
    if sections and len(sections) >= 2:
        return sections
    if heuristic_sections:
        return heuristic_sections
    if sections:
        return sections
    return [{"key": "full_text", "label": SECTION_LABELS["full_text"], "text": full_text}] if full_text.strip() else []


def _chunk_text(text: str, max_chars: int = 7000) -> list[str]:
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return []
    paragraphs = text.split("\n\n")
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 2 > max_chars and current:
            chunks.append(current.strip())
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current.strip():
        chunks.append(current.strip())
    return chunks


def load_translation_outline(paper_id: str) -> list[dict[str, Any]]:
    outline: list[dict[str, Any]] = []
    for index, section in enumerate(_load_section_texts(paper_id), start=1):
        chunks = _chunk_text(section.get("text") or "")
        if not chunks:
            continue
        outline.append(
            {
                "key": str(section.get("key") or f"section_{index}"),
                "label": str(section.get("label") or f"章节 {index}"),
                "chunk_count": len(chunks),
            }
        )
    return outline


def _translation_prompt(title: str, section_label: str, chunk: str, index: int, total: int) -> str:
    return f"""
请将下面论文正文片段忠实翻译为中文，适合中文科研人员阅读。
要求：
1. 只翻译原文，不添加原文没有的信息。
2. 保留专业术语、化学式、变量、单位、图表编号和引用编号。
3. 不确定的术语可保留英文并在括号内给出中文。
4. 输出必须是合法 JSON，不要输出 Markdown。

输出 JSON：
{{
  "chunk_index": {index},
  "total_chunks": {total},
  "translation": "中文翻译"
}}

论文标题：{title}
当前章节：{section_label}
片段 {index}/{total}：
{chunk}
""".strip()


def _section_markdown(sections: list[dict[str, Any]]) -> str:
    parts = []
    for section in sections:
        translation = str(section.get("translation") or "").strip()
        if not translation:
            continue
        label = str(section.get("label") or SECTION_LABELS.get(str(section.get("key") or ""), "章节"))
        parts.append(f"## {label}\n\n{translation}")
    return "\n\n".join(parts)


def translate_paper_full_text(
    paper_id: str,
    force: bool = False,
    progress_callback: ProgressCallback | None = None,
    cancel_checker: CancelChecker | None = None,
) -> dict:
    cached = load_translation(paper_id)
    if cached and not force and cached.get("status", "done") == "done":
        return cached

    paper = fetch_one("SELECT title FROM papers WHERE paper_id = ?", (paper_id,)) or {}
    source_sections = _load_section_texts(paper_id)
    if not source_sections:
        raise ValueError("没有可翻译的全文文本，请先重新处理本文献或确认 PDF 不是扫描版。")

    section_jobs: list[dict[str, Any]] = []
    for section in source_sections:
        chunks = _chunk_text(section["text"])
        if chunks:
            section_jobs.append({**section, "chunks": chunks})
    if not section_jobs:
        raise ValueError("没有可翻译的章节文本，请先重新处理本文献或确认 PDF 不是扫描版。")

    client = LLMClient()
    translated_sections: list[dict[str, Any]] = []
    raw_outputs: list[str] = []
    total = sum(len(section["chunks"]) for section in section_jobs)
    completed_chunks = 0
    json_path, txt_path = translation_paths(paper_id)

    def save_payload(status: str) -> dict:
        translation_text = _section_markdown(translated_sections)
        payload = {
            "paper_id": paper_id,
            "title": paper.get("title") or "",
            "chunk_count": total,
            "translated_chunks": completed_chunks,
            "status": status,
            "translation_sections": translated_sections,
            "translation_text": translation_text,
            "raw_outputs": raw_outputs,
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        txt_path.write_text(translation_text, encoding="utf-8")
        return payload

    for section in section_jobs:
        section_parts: list[str] = []
        section_total = len(section["chunks"])
        for section_index, chunk in enumerate(section["chunks"], start=1):
            if cancel_checker and cancel_checker():
                if progress_callback:
                    progress_callback(completed_chunks, total, "翻译已取消，已保存当前进度")
                if section_parts:
                    translated_sections.append(
                        {
                            "key": section["key"],
                            "label": section["label"],
                            "translation": "\n\n".join(section_parts).strip(),
                            "chunk_count": section_total,
                            "translated_chunks": len(section_parts),
                        }
                    )
                return save_payload("cancelled")
            if progress_callback:
                progress_callback(
                    completed_chunks,
                    total,
                    f"正在翻译：{section['label']} {section_index}/{section_total}",
                )
            prompt = _translation_prompt(
                str(paper.get("title") or ""),
                str(section["label"]),
                chunk,
                section_index,
                section_total,
            )
            result = client.complete_json(prompt, temperature=0.1)
            data = result.parsed_json or find_json_object(result.raw_response)
            translation = str(data.get("translation") or data.get("raw_response") or result.raw_response or "")
            section_parts.append(translation.strip())
            raw_outputs.append(result.raw_response)
            completed_chunks += 1
            save_payload("running")
            if progress_callback:
                progress_callback(completed_chunks, total, f"已完成：{section['label']} {section_index}/{section_total}")
        translated_sections.append(
            {
                "key": section["key"],
                "label": section["label"],
                "translation": "\n\n".join(section_parts).strip(),
                "chunk_count": section_total,
                "translated_chunks": len(section_parts),
            }
        )
        save_payload("running")

    return save_payload("done")
