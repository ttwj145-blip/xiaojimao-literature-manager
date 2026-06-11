from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from config.settings import get_settings
from database.db import execute, fetch_all, fetch_one
from llm.client import LLMClient
from utils.text_utils import find_json_object
from utils.file_utils import sanitize_filename_part, unique_path


DEFAULT_GROUP = "未分组"
GROUP_COLORS = ["#fff39c", "#bfeee0", "#e7f3f8", "#ffe4ef", "#efe7ff", "#ffd8a8"]


def normalize_group_name(group_name: str | None) -> str:
    cleaned = (group_name or "").strip()
    return cleaned or DEFAULT_GROUP


def group_dir(group_name: str | None) -> Path:
    settings = get_settings()
    safe_group = sanitize_filename_part(normalize_group_name(group_name), max_length=80)
    path = settings.papers_dir / safe_group
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_default_group() -> None:
    execute(
        """
        INSERT OR IGNORE INTO paper_groups (group_name, description, color)
        VALUES (?, ?, ?)
        """,
        (DEFAULT_GROUP, "默认分组", GROUP_COLORS[0]),
    )


def list_groups(include_default: bool = True) -> list[str]:
    ensure_default_group()
    rows = fetch_all(
        """
        SELECT group_name FROM (
            SELECT group_name
            FROM paper_groups
            UNION
            SELECT DISTINCT COALESCE(NULLIF(group_name, ''), ?) AS group_name
            FROM papers
        )
        ORDER BY CASE WHEN group_name = ? THEN 0 ELSE 1 END, group_name COLLATE NOCASE
        """,
        (DEFAULT_GROUP, DEFAULT_GROUP),
    )
    groups = []
    for row in rows:
        group = normalize_group_name(row.get("group_name"))
        if group not in groups:
            groups.append(group)
    if include_default and DEFAULT_GROUP not in groups:
        groups.insert(0, DEFAULT_GROUP)
    return groups


def create_group(group_name: str, description: str = "", color: str | None = None) -> str:
    normalized = normalize_group_name(group_name)
    existing = fetch_one("SELECT description, color FROM paper_groups WHERE group_name = ?", (normalized,))
    if existing:
        execute(
            """
            UPDATE paper_groups
            SET description = ?, color = ?, updated_at = CURRENT_TIMESTAMP
            WHERE group_name = ?
            """,
            (
                description if description else existing.get("description") or "",
                color or existing.get("color") or GROUP_COLORS[0],
                normalized,
            ),
        )
    else:
        execute(
            """
            INSERT INTO paper_groups (group_name, description, color, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (normalized, description, color or GROUP_COLORS[0]),
        )
    group_dir(normalized)
    return normalized


def update_group_details(group_name: str, description: str = "", color: str | None = None) -> str:
    normalized = normalize_group_name(group_name)
    ensure_default_group()
    execute(
        """
        INSERT INTO paper_groups (group_name, description, color, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(group_name) DO UPDATE SET
            description = excluded.description,
            color = excluded.color,
            updated_at = CURRENT_TIMESTAMP
        """,
        (normalized, description, color or GROUP_COLORS[0]),
    )
    group_dir(normalized)
    return normalized


def group_summary() -> list[dict[str, Any]]:
    ensure_default_group()
    group_rows = fetch_all(
        """
        SELECT group_name, description, color
        FROM paper_groups
        ORDER BY CASE WHEN group_name = ? THEN 0 ELSE 1 END, group_name COLLATE NOCASE
        """,
        (DEFAULT_GROUP,),
    )
    count_rows = fetch_all(
        """
        SELECT COALESCE(NULLIF(group_name, ''), ?) AS group_name, COUNT(paper_id) AS paper_count
        FROM papers
        GROUP BY COALESCE(NULLIF(group_name, ''), ?)
        """,
        (DEFAULT_GROUP, DEFAULT_GROUP),
    )
    counts = {normalize_group_name(row.get("group_name")): int(row.get("paper_count") or 0) for row in count_rows}
    summary: dict[str, dict[str, Any]] = {}
    for row in group_rows:
        name = normalize_group_name(row.get("group_name"))
        summary[name] = {
            "group_name": name,
            "description": row.get("description") or "",
            "color": row.get("color") or GROUP_COLORS[len(summary) % len(GROUP_COLORS)],
            "paper_count": counts.get(name, 0),
        }
    for name, count in counts.items():
        if name not in summary:
            summary[name] = {
                "group_name": name,
                "description": "",
                "color": GROUP_COLORS[len(summary) % len(GROUP_COLORS)],
                "paper_count": count,
            }
    if DEFAULT_GROUP not in summary:
        summary[DEFAULT_GROUP] = {
            "group_name": DEFAULT_GROUP,
            "description": "默认分组",
            "color": GROUP_COLORS[0],
            "paper_count": 0,
        }
    return sorted(
        summary.values(),
        key=lambda item: (0 if item["group_name"] == DEFAULT_GROUP else 1, item["group_name"].casefold()),
    )


def rename_group(old_name: str, new_name: str, description: str = "", color: str | None = None) -> str:
    old = normalize_group_name(old_name)
    new = normalize_group_name(new_name)
    old_info = fetch_one("SELECT * FROM paper_groups WHERE group_name = ?", (old,)) or {}
    create_group(new, description or old_info.get("description") or "", color or old_info.get("color") or GROUP_COLORS[0])
    paper_ids = [
        row["paper_id"]
        for row in fetch_all(
            "SELECT paper_id FROM papers WHERE COALESCE(NULLIF(group_name, ''), ?) = ?",
            (DEFAULT_GROUP, old),
        )
    ]
    for paper_id in paper_ids:
        move_paper_to_group(paper_id, new)
    if old != DEFAULT_GROUP and old != new:
        execute("DELETE FROM paper_groups WHERE group_name = ?", (old,))
        try:
            old_dir = group_dir(old)
            if old_dir.exists() and not any(old_dir.iterdir()):
                old_dir.rmdir()
        except OSError:
            pass
    return new


def delete_or_merge_group(group_name: str, target_group: str = DEFAULT_GROUP) -> None:
    source = normalize_group_name(group_name)
    target = normalize_group_name(target_group)
    if source == DEFAULT_GROUP:
        return
    create_group(target)
    paper_ids = [
        row["paper_id"]
        for row in fetch_all(
            "SELECT paper_id FROM papers WHERE COALESCE(NULLIF(group_name, ''), ?) = ?",
            (DEFAULT_GROUP, source),
        )
    ]
    for paper_id in paper_ids:
        move_paper_to_group(paper_id, target)
    execute("DELETE FROM paper_groups WHERE group_name = ?", (source,))
    try:
        source_dir = group_dir(source)
        if source_dir.exists() and not any(source_dir.iterdir()):
            source_dir.rmdir()
    except OSError:
        pass


def move_paper_to_group(paper_id: str, group_name: str | None) -> Path | None:
    paper = fetch_one("SELECT paper_id, stored_filename, stored_path FROM papers WHERE paper_id = ?", (paper_id,))
    if not paper:
        return None

    normalized = normalize_group_name(group_name)
    execute(
        """
        INSERT OR IGNORE INTO paper_groups (group_name, description, color)
        VALUES (?, '', ?)
        """,
        (normalized, GROUP_COLORS[0]),
    )
    source = Path(paper.get("stored_path") or "")
    stored_filename = paper.get("stored_filename") or source.name

    if source.exists():
        destination = group_dir(normalized) / stored_filename
        if source.resolve() != destination.resolve():
            destination = unique_path(destination)
            shutil.move(str(source), str(destination))
        final_path = destination
    else:
        final_path = group_dir(normalized) / stored_filename

    execute(
        """
        UPDATE papers
        SET group_name = ?, stored_filename = ?, stored_path = ?, updated_at = CURRENT_TIMESTAMP
        WHERE paper_id = ?
        """,
        (normalized, final_path.name, str(final_path), paper_id),
    )
    execute(
        "UPDATE matrix SET group_name = ?, updated_at = CURRENT_TIMESTAMP WHERE paper_id = ?",
        (normalized, paper_id),
    )
    return final_path


def update_paper_group(paper_id: str, group_name: str | None) -> None:
    move_paper_to_group(paper_id, group_name)


def suggest_group_for_text(filename: str, title: str = "", abstract: str = "", keywords: str = "") -> dict[str, Any]:
    groups = list_groups()
    haystack = f"{filename} {title} {abstract} {keywords}".lower()
    for group in groups:
        if group != DEFAULT_GROUP and group.lower() in haystack:
            return {"group_name": group, "reason": "文件名或元数据中出现了现有分组名", "confidence": 0.85}

    prompt = f"""
请根据文献文件名和元数据建议最合适的文献分组。只能从 existing_groups 里选择，或建议一个新的简短中文分组名。
输出合法 JSON：
{{
  "group_name": "分组名",
  "reason": "为什么这样分组",
  "confidence": 0.0
}}

existing_groups: {groups}
filename: {filename}
title: {title}
abstract: {abstract[:2000]}
keywords: {keywords}
""".strip()
    result = LLMClient().complete_json(prompt, temperature=0.1)
    data = result.parsed_json or find_json_object(result.raw_response)
    suggested = normalize_group_name(str(data.get("group_name") or DEFAULT_GROUP))
    if suggested not in groups and not suggested.strip():
        suggested = DEFAULT_GROUP
    return {
        "group_name": suggested,
        "reason": data.get("reason") or "根据文件名和元数据自动建议",
        "confidence": float(data.get("confidence") or 0),
    }
