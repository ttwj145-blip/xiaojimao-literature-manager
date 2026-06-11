from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from config.settings import get_settings
from core.exporter import export_matrix
from core.figure_extractor import build_figure_board, extract_figures
from core.importer import (
    delete_paper,
    find_incoming_pdfs,
    import_incoming,
    import_pdf,
    process_paper,
)
from core.matrix_builder import (
    build_matrix,
    build_matrix_for_paper,
    fill_blank_matrix,
    fill_blank_matrix_for_paper,
    load_matrix_df,
    update_editable_fields,
)
from core.paper_groups import (
    DEFAULT_GROUP,
    GROUP_COLORS,
    create_group,
    delete_or_merge_group,
    group_summary,
    list_groups,
    normalize_group_name,
    rename_group,
    suggest_group_for_text,
    update_group_details,
    update_paper_group,
)
from core.pdf_text import extract_pdf_text
from core.review_writer import (
    audit_review_nature_style,
    build_evidence_table,
    build_review_outline,
    draft_review_from_outline,
    relink_review_outline,
    review_dir,
    write_review,
)
from core.task_state import (
    cancel_task_now,
    clear_task,
    finish_task,
    is_cancel_requested,
    read_task_status,
    request_cancel_task,
    start_task,
    write_task_status,
)
from core.translator import load_translation, load_translation_outline, translate_paper_full_text
from database.db import execute, fetch_all, fetch_one, init_db
from llm.client import LLMClient
from utils.text_utils import compact_text
from utils.logging_utils import log_step


APP_NAME = "小鸡毛文献库"


st.set_page_config(page_title=APP_NAME, layout="wide")


APP_CSS = """
<style>
  :root {
    --ink: #1f2933;
    --line: #1f2933;
    --paper: #fffdf2;
    --mint: #bfeee0;
    --yellow: #fff39c;
    --blue: #e7f3f8;
    --pink: #ffe4ef;
    --lavender: #efe7ff;
  }
  .stApp {
    color: var(--ink);
    background-color: #fffdf2;
    background-image: radial-gradient(#e8dfbf 0.8px, transparent 0.8px);
    background-size: 18px 18px;
  }
  header[data-testid="stHeader"] {
    background: transparent;
    height: 2.35rem;
  }
  .block-container {
    padding: 0.45rem 1.7rem 3rem 1.7rem;
    max-width: 1580px;
  }
  section[data-testid="stSidebar"] {
    border-right: 4px solid var(--line);
    background: #fafafa;
  }
  section[data-testid="stSidebar"] h1,
  section[data-testid="stSidebar"] h2,
  section[data-testid="stSidebar"] h3 {
    font-size: 1.35rem !important;
  }
  .brand-dog {
    margin: 0.45rem 0 0.9rem 0;
    text-align: center;
  }
  .brand-dog img {
    display: block;
    width: min(100%, 190px);
    max-height: 150px;
    object-fit: contain;
    margin: 0 auto;
    border-radius: 10px;
  }
  .corner-dog {
    position: fixed;
    right: 1.05rem;
    bottom: 0.9rem;
    width: 122px;
    z-index: 999;
    pointer-events: none;
    opacity: 0.95;
    filter: drop-shadow(3px 3px 0 rgba(31, 41, 51, 0.14));
  }
  .corner-dog img {
    width: 100%;
    height: auto;
    object-fit: contain;
    border-radius: 8px;
  }
  @media (max-width: 900px) {
    .corner-dog {
      width: 78px;
      opacity: 0.78;
    }
  }
  section[data-testid="stSidebar"] [role="radiogroup"] label {
    border: 2px solid transparent;
    border-radius: 4px;
    padding: 0.35rem 0.55rem;
    margin: 0.22rem 0;
    background: #fff;
  }
  section[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
    background: var(--yellow);
    border-color: var(--line);
    box-shadow: 3px 3px 0 var(--line);
    font-weight: 700;
  }
  h1 {
    font-size: 2.15rem !important;
    letter-spacing: 0;
    margin-bottom: 1rem;
    font-weight: 900 !important;
  }
  h2, h3 {
    letter-spacing: 0;
    font-weight: 850 !important;
  }
  label, .stMarkdown p {
    color: #1f2933;
  }
  .panel {
    border: 3px solid var(--line);
    background: #fff;
    border-radius: 6px;
    box-shadow: 4px 4px 0 rgba(31, 41, 51, 0.16);
    padding: 1rem;
    margin: 0.8rem 0;
  }
  .soft-panel {
    border: 2px solid #d1d9e0;
    background: #fff;
    border-radius: 7px;
    padding: 0.95rem;
    margin: 0.7rem 0;
  }
  .status-running {
    border: 3px solid var(--line);
    background: var(--blue);
    border-radius: 6px;
    padding: 0.85rem 1rem;
    margin-bottom: 1rem;
  }
  .status-done {
    border: 3px solid var(--line);
    background: var(--mint);
    border-radius: 6px;
    padding: 0.85rem 1rem;
    margin-bottom: 1rem;
  }
  .paper-title {
    font-size: 1rem;
    font-weight: 750;
    line-height: 1.35;
  }
  .detail-hero {
    border: 3px solid var(--line);
    background: #fff;
    border-radius: 6px;
    box-shadow: 4px 4px 0 rgba(31, 41, 51, 0.16);
    padding: 1rem 1.1rem;
    margin: 0.8rem 0 1rem 0;
  }
  .detail-title {
    font-size: 1.55rem;
    line-height: 1.28;
    font-weight: 900;
    color: #101828;
    margin-bottom: 0.38rem;
    overflow-wrap: anywhere;
  }
  .detail-title-cn {
    font-size: 1.12rem;
    line-height: 1.45;
    font-weight: 850;
    color: #344054;
    margin-bottom: 0.85rem;
    overflow-wrap: anywhere;
  }
  .detail-nav {
    margin: 0.55rem 0 1rem 0;
    padding: 0.55rem 0.65rem;
    border: 3px solid var(--line);
    border-radius: 6px;
    background: #fffdf2;
    box-shadow: 3px 3px 0 rgba(31, 41, 51, 0.14);
  }
  .meta-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 0.55rem;
    margin-top: 0.5rem;
  }
  .meta-item {
    border: 2px solid var(--line);
    background: #fff8bd;
    border-radius: 5px;
    padding: 0.52rem 0.65rem;
    min-height: 68px;
  }
  .meta-label {
    font-size: 0.78rem;
    font-weight: 900;
    color: #475467;
    margin-bottom: 0.18rem;
  }
  .meta-value {
    font-size: 0.96rem;
    font-weight: 700;
    overflow-wrap: anywhere;
    color: #101828;
  }
  .section-title {
    display: inline-block;
    border: 2px solid var(--line);
    border-radius: 4px;
    background: var(--yellow);
    padding: 0.18rem 0.55rem;
    box-shadow: 2px 2px 0 var(--line);
    font-weight: 900;
    margin: 0.25rem 0 0.45rem 0;
  }
  div[data-testid="stExpander"] summary {
    font-size: 1rem !important;
    font-weight: 900 !important;
    color: #101828 !important;
    background: rgba(255, 243, 156, 0.42);
  }
  div[data-testid="stExpander"] summary:hover,
  div[data-testid="stExpander"] summary:focus,
  div[data-testid="stExpander"] summary:active,
  button:hover,
  button:focus,
  button:active,
  .stMarkdown,
  .stMarkdown * {
    color: #101828 !important;
    opacity: 1 !important;
  }
  div[data-testid="stTextArea"] textarea {
    color: #101828 !important;
    font-size: 0.96rem !important;
    line-height: 1.55 !important;
    opacity: 1 !important;
    background: rgba(255, 255, 255, 0.96) !important;
  }
  .translation-reading {
    border: 3px solid var(--line);
    background: #fffef7;
    border-radius: 6px;
    box-shadow: 4px 4px 0 rgba(31, 41, 51, 0.14);
    padding: 1.05rem 1.1rem;
    max-height: 76vh;
    overflow-y: auto;
    font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", Arial, sans-serif;
    font-size: 1.02rem;
    line-height: 1.82;
    color: #111827;
    text-align: justify;
  }
  .translation-reading p {
    margin: 0 0 0.95rem 0;
  }
  .side-figure-panel {
    border: 3px solid var(--line);
    background: #f4fbff;
    border-radius: 6px;
    box-shadow: 4px 4px 0 rgba(31, 41, 51, 0.14);
    padding: 0.85rem;
    max-height: 78vh;
    overflow-y: auto;
  }
  .review-box {
    border: 3px solid var(--line);
    border-radius: 6px;
    background: #fffef7;
    box-shadow: 4px 4px 0 rgba(31, 41, 51, 0.16);
    padding: 1rem;
    margin: 0.8rem 0;
  }
  .muted {
    color: #667085;
    font-size: 0.88rem;
  }
  .matrix-card {
    border: 3px solid var(--line);
    border-radius: 6px;
    padding: 1rem;
    margin: 0.95rem 0;
    box-shadow: 4px 4px 0 rgba(31, 41, 51, 0.15);
  }
  .matrix-card.c0 { background: #fffdf2; }
  .matrix-card.c1 { background: #effaf6; }
  .matrix-card.c2 { background: #f4f0ff; }
  .matrix-card.c3 { background: #fff1f6; }
  .matrix-card.c4 { background: #eef8ff; }
  .matrix-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 0.72rem;
    margin-top: 0.9rem;
  }
  .field-box {
    border: 2px solid var(--line);
    border-radius: 5px;
    padding: 0.72rem;
    background: rgba(255, 255, 255, 0.82);
    min-height: 112px;
  }
  .field-box.g0 { background: #fff8bd; }
  .field-box.g1 { background: #dff6ef; }
  .field-box.g2 { background: #e8f4fb; }
  .field-box.g3 { background: #ffe5ef; }
  .field-label {
    color: #475467;
    font-size: 0.78rem;
    font-weight: 800;
    margin-bottom: 0.22rem;
  }
  .field-value {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    line-height: 1.45;
  }
  .stButton button {
    border: 2px solid var(--line);
    border-radius: 5px;
    box-shadow: 2px 2px 0 var(--line);
  }
  div[data-testid="stDataFrame"] {
    border: 2px solid #d1d9e0;
    border-radius: 6px;
  }
  div[data-testid="stDataFrame"] div[role="gridcell"] {
    white-space: pre-wrap !important;
    align-items: flex-start !important;
    line-height: 1.38 !important;
  }
  .assistant-card {
    border: 3px solid var(--line);
    border-radius: 6px;
    background: #fffef7;
    box-shadow: 4px 4px 0 rgba(31, 41, 51, 0.16);
    padding: 1rem;
    margin: 0.75rem 0;
  }
  .assistant-answer {
    white-space: pre-wrap;
    line-height: 1.62;
    font-size: 1.02rem;
  }
  .assistant-evidence {
    border: 2px solid var(--line);
    border-radius: 5px;
    background: #eef8ff;
    padding: 0.62rem 0.72rem;
    margin: 0.45rem 0;
  }
</style>
"""


st.markdown(APP_CSS, unsafe_allow_html=True)


@st.cache_resource
def bootstrap() -> None:
    get_settings().ensure_dirs()
    init_db()


def refresh() -> None:
    st.cache_data.clear()
    st.rerun()


def dog_assets_dir() -> Path:
    path = Path(__file__).parent / "assets" / "dogs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def dog_order_path() -> Path:
    return dog_assets_dir() / "order.json"


def load_dog_order() -> list[str]:
    path = dog_order_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [str(item) for item in data] if isinstance(data, list) else []
    except Exception:
        return []


def save_dog_order(names: list[str]) -> None:
    dog_order_path().write_text(json.dumps(names, ensure_ascii=False, indent=2), encoding="utf-8")


def dog_image_files() -> list[Path]:
    allowed = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
    files = sorted(
        [path for path in dog_assets_dir().iterdir() if path.is_file() and path.suffix.lower() in allowed],
        key=lambda path: path.name.casefold(),
    )
    order = load_dog_order()
    if not order:
        return files
    file_map = {path.name: path for path in files}
    ordered = [file_map[name] for name in order if name in file_map]
    remaining = [path for path in files if path.name not in set(order)]
    return ordered + remaining


def image_data_uri(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def dog_img_html(index: int = 0, alt: str = "线条小狗") -> str:
    files = dog_image_files()
    if not files:
        return ""
    path = files[index % len(files)]
    return f'<img src="{image_data_uri(path)}" alt="{escape_html(alt)}">'


def render_dog_decor() -> None:
    img = dog_img_html(index=1)
    if img:
        st.markdown(f'<div class="corner-dog">{img}</div>', unsafe_allow_html=True)


def parse_summary_json_value(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(str(value))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def extract_title_cn_from_payload(payload: dict[str, Any]) -> str:
    for key in ["title_cn", "chinese_title", "中文标题"]:
        value = payload.get(key)
        if value:
            return str(value).strip()
    return ""


def translate_title_to_chinese(paper: dict[str, Any]) -> str:
    title = str(paper.get("title") or "").strip()
    if not title:
        return ""
    prompt = f"""
请把下面的英文论文标题翻译成适合中文科研人员阅读的中文标题。

要求：
1. 只翻译标题，不要补充论文中没有的信息。
2. 保留必要的材料名、化学式、晶面指数、缩写和专有名词。
3. 标题要自然、准确、简洁。
4. 输出必须是合法 JSON，不要输出 Markdown。

输出 JSON：
{{
  "title_cn": "中文标题"
}}

英文标题：{title}
期刊：{paper.get("journal") or ""}
年份：{paper.get("year") or ""}
DOI：{paper.get("doi") or ""}
""".strip()
    result = LLMClient().complete_json(prompt, temperature=0.1)
    data = result.parsed_json or {}
    title_cn = str(data.get("title_cn") or data.get("中文标题") or "").strip()
    if not title_cn and data.get("raw_response"):
        title_cn = str(data.get("raw_response") or "").strip()
    if title_cn.startswith("{") or len(title_cn) > 220:
        return ""
    return title_cn


def save_paper_title_cn(paper: dict[str, Any], title_cn: str) -> None:
    paper_id = str(paper.get("paper_id") or "")
    if not paper_id or not title_cn.strip():
        return
    execute(
        """
        INSERT INTO matrix
        (paper_id, title, title_cn, first_author, year, journal, doi, group_name, relevance_score)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
        ON CONFLICT(paper_id) DO UPDATE SET
            title = COALESCE(NULLIF(excluded.title, ''), title),
            title_cn = excluded.title_cn,
            first_author = COALESCE(NULLIF(excluded.first_author, ''), first_author),
            year = COALESCE(NULLIF(excluded.year, ''), year),
            journal = COALESCE(NULLIF(excluded.journal, ''), journal),
            doi = COALESCE(NULLIF(excluded.doi, ''), doi),
            group_name = COALESCE(NULLIF(excluded.group_name, ''), group_name),
            updated_at = CURRENT_TIMESTAMP
        """,
        (
            paper_id,
            paper.get("title") or "",
            title_cn.strip(),
            paper.get("first_author") or "",
            paper.get("year") or "",
            paper.get("journal") or "",
            paper.get("doi") or "",
            paper.get("group_name") or DEFAULT_GROUP,
        ),
    )
    log_step(paper_id, "title_cn", "success", f"中文标题已更新：{title_cn.strip()}")


def translate_titles_for_papers(paper_ids: list[str]) -> tuple[int, list[str]]:
    unique_ids = []
    for paper_id in paper_ids:
        text_id = str(paper_id)
        if text_id and text_id not in unique_ids:
            unique_ids.append(text_id)
    failures: list[str] = []
    updated = 0
    progress = st.progress(0, text="准备翻译中文标题...")
    total = len(unique_ids)
    for index, paper_id in enumerate(unique_ids, start=1):
        progress.progress((index - 1) / max(total, 1), text=f"正在翻译中文标题 {index}/{total}")
        paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
        if not paper:
            failures.append(f"{paper_id}: 未找到文献")
            continue
        try:
            title_cn = translate_title_to_chinese(paper)
            if title_cn:
                save_paper_title_cn(paper, title_cn)
                updated += 1
            else:
                failures.append(f"{paper.get('title') or paper_id}: 未得到有效中文标题")
                log_step(paper_id, "title_cn", "warning", "未得到有效中文标题")
        except Exception as exc:
            failures.append(f"{paper.get('title') or paper_id}: {exc}")
            log_step(paper_id, "title_cn", "error", str(exc))
    progress.progress(1.0, text=f"完成：已更新 {updated}/{total} 个中文标题")
    return updated, failures


def title_translation_job_id() -> str:
    return "title_translation"


def _unique_paper_ids(paper_ids: list[str]) -> list[str]:
    unique_ids: list[str] = []
    for paper_id in paper_ids:
        text_id = str(paper_id or "").strip()
        if text_id and text_id not in unique_ids:
            unique_ids.append(text_id)
    return unique_ids


def _run_title_translation_job(paper_ids: list[str]) -> None:
    job_id = title_translation_job_id()
    unique_ids = _unique_paper_ids(paper_ids)
    total = len(unique_ids)
    results: list[dict[str, str]] = []
    updated = 0
    try:
        start_task(job_id, total=total, label="中文标题后台翻译")
        if total == 0:
            finish_task(job_id, status="done", message="没有需要翻译的文献")
            return
        if not get_settings().openai_api_key:
            finish_task(job_id, status="failed", message="未配置 OPENAI_API_KEY，无法翻译中文标题")
            return

        for index, paper_id in enumerate(unique_ids, start=1):
            if is_cancel_requested(job_id):
                write_task_status(job_id, results=results)
                finish_task(job_id, status="cancelled", message=f"已取消：已处理 {index - 1}/{total}")
                return

            paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
            title = str((paper or {}).get("title") or paper_id)
            write_task_status(
                job_id,
                status="cancelling" if is_cancel_requested(job_id) else "running",
                current=index,
                total=total,
                progress=(index - 1) / max(total, 1),
                step="title_cn",
                message=f"正在翻译 {index}/{total}：{compact_text(title, 48)}",
            )
            if not paper:
                results.append({"paper_id": paper_id, "status": "failed", "message": "未找到文献"})
                continue
            try:
                title_cn = translate_title_to_chinese(paper)
                if title_cn:
                    save_paper_title_cn(paper, title_cn)
                    updated += 1
                    results.append({"paper_id": paper_id, "status": "success", "message": title_cn})
                else:
                    message = "未得到有效中文标题"
                    log_step(paper_id, "title_cn", "warning", message)
                    results.append({"paper_id": paper_id, "status": "failed", "message": message})
            except Exception as exc:
                log_step(paper_id, "title_cn", "error", str(exc))
                results.append({"paper_id": paper_id, "status": "failed", "message": str(exc)})

            write_task_status(
                job_id,
                current=index,
                total=total,
                progress=index / max(total, 1),
                message=f"已处理 {index}/{total}",
                results=results,
            )

        finish_task(job_id, status="done", message=f"完成：已更新 {updated}/{total} 个中文标题")
    except Exception as exc:
        finish_task(job_id, status="failed", message=str(exc))


def start_background_title_translation(paper_ids: list[str]) -> None:
    clear_task(title_translation_job_id())
    thread = threading.Thread(target=_run_title_translation_job, args=(_unique_paper_ids(paper_ids),), daemon=True)
    thread.start()


def title_translation_task_panel() -> dict[str, Any]:
    job_id = title_translation_job_id()
    status = read_task_status(job_id)
    if not status:
        return {}
    is_active = status.get("status") in {"running", "cancelling"}
    css_class = "status-running" if is_active else "status-done"
    progress = float(status.get("progress") or 0)
    st.markdown(
        f"""
        <div class="{css_class}">
          <strong>中文标题翻译任务：</strong>{escape_html(status.get("message") or "")}
          <span class="muted"> | {escape_html(status.get("status") or "")}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(min(max(progress, 0), 1))
    cols = st.columns([1, 1, 1, 4])
    with cols[0]:
        st.caption(f"{int(progress * 100)}%")
    with cols[1]:
        if is_active and st.button("刷新标题进度", key="refresh_title_translation"):
            refresh()
        elif not is_active and st.button("清除标题任务", key="clear_title_translation"):
            clear_task(job_id)
            st.cache_data.clear()
            refresh()
    with cols[2]:
        if is_active:
            disabled = bool(status.get("cancel_requested"))
            if st.button("停止标题翻译", disabled=disabled, key="cancel_title_translation"):
                request_cancel_task(job_id)
                refresh()
    failures = [item for item in status.get("results", []) if item.get("status") == "failed"]
    if failures:
        with st.expander("查看中文标题翻译失败项"):
            st.dataframe(pd.DataFrame(failures), use_container_width=True, hide_index=True)
    return status


@st.cache_data(ttl=3)
def load_papers() -> pd.DataFrame:
    rows = fetch_all(
        """
        SELECT
            p.*,
            COALESCE(m.title_cn, '') AS title_cn,
            s.summary_json AS summary_json
        FROM papers p
        LEFT JOIN matrix m ON m.paper_id = p.paper_id
        LEFT JOIN summaries s ON s.paper_id = p.paper_id
        ORDER BY p.import_time DESC
        """
    )
    for row in rows:
        if not str(row.get("title_cn") or "").strip():
            row["title_cn"] = extract_title_cn_from_payload(parse_summary_json_value(row.get("summary_json")))
    return pd.DataFrame(rows)


@st.cache_data(ttl=3)
def load_logs(paper_id: str | None = None) -> pd.DataFrame:
    if paper_id:
        rows = fetch_all("SELECT * FROM processing_logs WHERE paper_id = ? ORDER BY created_at DESC LIMIT 150", (paper_id,))
    else:
        rows = fetch_all("SELECT * FROM processing_logs ORDER BY created_at DESC LIMIT 150")
    return pd.DataFrame(rows)


def escape_html(value: Any) -> str:
    text = str(value or "")
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def paragraphs_to_html(text: str) -> str:
    paragraphs = [part.strip() for part in str(text or "").split("\n\n") if part.strip()]
    if not paragraphs:
        return ""
    return "\n".join(f"<p>{escape_html(part)}</p>" for part in paragraphs)


def color_option_label(color: str) -> str:
    names = {
        "#fff39c": "黄色",
        "#bfeee0": "薄荷绿",
        "#e7f3f8": "浅蓝",
        "#ffe4ef": "粉色",
        "#efe7ff": "淡紫",
        "#ffd8a8": "橙色",
    }
    return f"{names.get(color, color)}  {color}"


def render_group_cards(groups: list[dict[str, Any]]) -> None:
    if not groups:
        st.info("暂无分组。")
        return
    st.caption(f"当前共有 {len(groups)} 个分组。下方会显示所有分组，包括暂时没有文献的空分组。")
    for start in range(0, len(groups), 3):
        cols = st.columns(3)
        for col, group in zip(cols, groups[start : start + 3]):
            color = group.get("color") or "#fff39c"
            with col.container(border=True):
                st.markdown(
                    f"""
                    <div style="height:12px;background:{escape_html(color)};border:2px solid #1f2933;border-radius:4px;margin-bottom:8px;"></div>
                    <div style="font-weight:900;font-size:1.05rem;">{escape_html(group.get("group_name"))}</div>
                    <div style="margin-top:0.35rem;">{escape_html(group.get("description") or "暂无说明")}</div>
                    <div class="muted" style="margin-top:0.45rem;">{escape_html(color_option_label(color))} | {int(group.get("paper_count") or 0)} 篇文献</div>
                    """,
                    unsafe_allow_html=True,
                )
    overview = pd.DataFrame(
        [
            {
                "分组名称": item.get("group_name") or DEFAULT_GROUP,
                "文献数": int(item.get("paper_count") or 0),
                "说明": item.get("description") or "暂无说明",
                "颜色": color_option_label(item.get("color") or GROUP_COLORS[0]),
            }
            for item in groups
        ]
    )
    st.dataframe(overview, use_container_width=True, hide_index=True)


def render_translation_editor(
    text: str,
    paper_id: str,
    font_size: int,
    line_height: float,
    font_family: str,
    default_color: str,
    highlight_color: str,
    editor_height: int = 720,
    storage_suffix: str = "",
) -> None:
    suffix = re.sub(r"[^a-zA-Z0-9_-]+", "_", storage_suffix.strip()) if storage_suffix else ""
    storage_key = f"translation_editor_{paper_id}" + (f"_{suffix}" if suffix else "")
    editor_html = f"""
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        body {{
          margin: 0;
          font-family: {escape_html(font_family)}, Microsoft YaHei, Arial, sans-serif;
          background: #fffef7;
          color: #111827;
        }}
        .toolbar {{
          position: sticky;
          top: 0;
          z-index: 10;
          display: flex;
          gap: 8px;
          align-items: center;
          flex-wrap: wrap;
          padding: 10px;
          background: #fff39c;
          border: 3px solid #1f2933;
          border-radius: 6px;
          box-shadow: 3px 3px 0 #1f2933;
          margin-bottom: 10px;
        }}
        button {{
          border: 2px solid #1f2933;
          background: #ffffff;
          border-radius: 5px;
          padding: 6px 10px;
          font-weight: 800;
          cursor: pointer;
        }}
        #editor {{
          border: 3px solid #1f2933;
          border-radius: 6px;
          box-shadow: 4px 4px 0 rgba(31,41,51,.16);
          padding: 18px 20px;
          height: {editor_height}px;
          min-height: {editor_height}px;
          max-height: {editor_height}px;
          overflow-y: auto;
          font-size: {font_size}px;
          line-height: {line_height};
          color: #111827;
          outline: none;
          text-align: justify;
          background: #fffef7;
        }}
        #editor p {{ margin: 0 0 0.9rem 0; }}
        .hint {{ font-size: 12px; color: #475467; font-weight: 700; }}
        .status {{
          min-width: 128px;
          font-size: 12px;
          color: #344054;
          font-weight: 800;
        }}
      </style>
    </head>
    <body>
      <div class="toolbar">
        <button onmousedown="event.preventDefault()" onclick="boldText()">加粗</button>
        <button onmousedown="event.preventDefault()" onclick="highlight()">高光</button>
        <button onmousedown="event.preventDefault()" onclick="foreColor()">应用文字色</button>
        <button onmousedown="event.preventDefault()" onclick="clearFormat()">清除格式</button>
        <button onmousedown="event.preventDefault()" onclick="saveDraft()">保存编辑</button>
        <button onmousedown="event.preventDefault()" onclick="restoreSource()">恢复原始译文</button>
        <button onmousedown="event.preventDefault()" onclick="copyHtml()">复制带格式内容</button>
        <span class="hint">先选中文字，再点击按钮。文字色/高光色在上方“阅读排版设置”中调整。</span>
        <span id="status" class="status"></span>
      </div>
      <div id="editor" contenteditable="true">{paragraphs_to_html(text)}</div>
      <script>
        const editor = document.getElementById('editor');
        const statusEl = document.getElementById('status');
        const storageKey = {json.dumps(storage_key)};
        const scrollKey = storageKey + '_scrollTop';
        const configuredTextColor = {json.dumps(default_color)};
        const configuredHighlightColor = {json.dumps(highlight_color)};
        const originalHtml = editor.innerHTML;
        const savedHtml = localStorage.getItem(storageKey);
        let savedRange = null;
        let saveTimer = null;

        if (savedHtml) {{
          editor.innerHTML = savedHtml;
          setStatus('已载入上次编辑');
        }}
        const savedScrollTop = localStorage.getItem(scrollKey);
        if (savedScrollTop) {{
          window.requestAnimationFrame(() => {{
            editor.scrollTop = Number(savedScrollTop) || 0;
          }});
        }}

        function setStatus(text) {{
          statusEl.textContent = text || '';
          if (text) {{
            window.clearTimeout(setStatus.timer);
            setStatus.timer = window.setTimeout(() => statusEl.textContent = '', 1800);
          }}
        }}

        function rangeBelongsToEditor(range) {{
          if (!range) return false;
          const node = range.commonAncestorContainer;
          return editor.contains(node.nodeType === Node.ELEMENT_NODE ? node : node.parentNode);
        }}

        function saveSelection() {{
          const selection = window.getSelection();
          if (!selection || selection.rangeCount === 0) return;
          const range = selection.getRangeAt(0);
          if (rangeBelongsToEditor(range)) {{
            savedRange = range.cloneRange();
          }}
        }}

        function restoreSelection() {{
          editor.focus();
          const selection = window.getSelection();
          if (savedRange && rangeBelongsToEditor(savedRange)) {{
            selection.removeAllRanges();
            selection.addRange(savedRange);
            return savedRange;
          }}
          if (selection && selection.rangeCount && rangeBelongsToEditor(selection.getRangeAt(0))) {{
            savedRange = selection.getRangeAt(0).cloneRange();
            return savedRange;
          }}
          return null;
        }}

        function persistSoon() {{
          window.clearTimeout(saveTimer);
          saveTimer = window.setTimeout(() => {{
            localStorage.setItem(storageKey, editor.innerHTML);
          }}, 250);
        }}

        function applySpan(styles) {{
          const range = restoreSelection();
          if (!range || range.collapsed) {{
            setStatus('请先选中文字');
            return false;
          }}
          const span = document.createElement('span');
          Object.entries(styles).forEach(([name, value]) => {{
            span.style[name] = value;
          }});
          try {{
            range.surroundContents(span);
          }} catch (error) {{
            const content = range.extractContents();
            span.appendChild(content);
            range.insertNode(span);
          }}
          const selection = window.getSelection();
          const nextRange = document.createRange();
          nextRange.selectNodeContents(span);
          selection.removeAllRanges();
          selection.addRange(nextRange);
          savedRange = nextRange.cloneRange();
          persistSoon();
          return true;
        }}

        function boldText() {{
          if (applySpan({{ fontWeight: '800' }})) {{
            setStatus('已加粗选区');
          }}
        }}

        function foreColor() {{
          const color = configuredTextColor;
          if (applySpan({{ color }})) {{
            setStatus('已应用文字颜色');
          }}
        }}

        function highlight() {{
          const color = configuredHighlightColor;
          if (applySpan({{ backgroundColor: color, boxDecorationBreak: 'clone', WebkitBoxDecorationBreak: 'clone' }})) {{
            setStatus('已高光选区');
          }}
        }}

        function clearFormat() {{
          const range = restoreSelection();
          if (!range || range.collapsed) {{
            setStatus('请先选中文字');
            return;
          }}
          document.execCommand('removeFormat', false, null);
          saveSelection();
          persistSoon();
          setStatus('已清除选区格式');
        }}

        function saveDraft() {{
          localStorage.setItem(storageKey, editor.innerHTML);
          setStatus('已保存到本机浏览器');
        }}

        function restoreSource() {{
          if (!window.confirm('恢复原始译文会清除当前浏览器里的富文本编辑内容。继续吗？')) return;
          editor.innerHTML = originalHtml;
          localStorage.removeItem(storageKey);
          savedRange = null;
          setStatus('已恢复原始译文');
        }}

        async function copyHtml() {{
          const html = editor.innerHTML;
          const text = editor.innerText;
          try {{
            await navigator.clipboard.write([
              new ClipboardItem({{
                'text/html': new Blob([html], {{ type: 'text/html' }}),
                'text/plain': new Blob([text], {{ type: 'text/plain' }})
              }})
            ]);
          }} catch (e) {{
            await navigator.clipboard.writeText(text);
          }}
          setStatus('已复制');
        }}

        editor.addEventListener('mouseup', saveSelection);
        editor.addEventListener('keyup', saveSelection);
        editor.addEventListener('input', persistSoon);
        editor.addEventListener('scroll', () => {{
          localStorage.setItem(scrollKey, String(editor.scrollTop || 0));
        }});
        document.addEventListener('selectionchange', saveSelection);
      </script>
    </body>
    </html>
    """
    components.html(editor_html, height=editor_height + 140, scrolling=False)


def read_json_or_raw(text: str) -> Any:
    try:
        return json.loads(text)
    except Exception:
        return {"raw": text}


def read_text_file(path: str | None, max_chars: int = 300000) -> str:
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8")[:max_chars]
    except Exception:
        return ""


def translation_sections_from_cache(cached: dict[str, Any]) -> list[dict[str, Any]]:
    def is_probable_subheading(text: str) -> bool:
        value = re.sub(r"\s+", " ", str(text or "").strip(" \t:：-—–.。")).strip()
        if len(value) < 2 or len(value) > 140:
            return False
        if not re.search(r"[\u4e00-\u9fffA-Za-z]", value):
            return False
        if not re.search(r"[\u4e00-\u9fff]", value):
            first_word = re.match(r"[A-Za-z]+", value)
            if first_word and first_word.group(0)[:1].islower():
                return False
        if not re.search(r"[\u4e00-\u9fff]", value) and re.search(r"[.!?]\s*$", value):
            return False
        if len(value.split()) > 18 and not re.search(r"[\u4e00-\u9fff]", value):
            return False
        return True

    def is_valid_subsection_number(number: str) -> bool:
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

    def numbered_subheadings(text: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        cursor = 0
        for raw_line in str(text or "").splitlines(keepends=True):
            rows.append({"raw": raw_line, "line": raw_line.strip(), "start": cursor, "end": cursor + len(raw_line)})
            cursor += len(raw_line)

        found: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            line = re.sub(r"^\s*#{1,4}\s*", "", str(row["line"])).strip()
            if not line or len(line) > 180:
                continue
            inline = re.match(r"^(\d+\.\d+(?:\.\d+)*)[.)]?\s*[:：\-–—.]?\s*(.+?)\s*$", line)
            if inline:
                number = inline.group(1).strip()
                heading = inline.group(2).strip()
                if is_valid_subsection_number(number) and is_probable_subheading(heading):
                    if not found or found[-1]["number"] != number:
                        found.append(
                            {
                                "number": number,
                                "label": f"{number} {heading}",
                                "heading_start": int(row["start"]),
                                "start": int(row["end"]),
                            }
                        )
                    continue

            standalone = re.match(r"^(\d+\.\d+(?:\.\d+)*)[.)]?\s*$", line)
            if not standalone:
                continue
            number = standalone.group(1).strip()
            if not is_valid_subsection_number(number):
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
            if is_probable_subheading(heading):
                if not found or found[-1]["number"] != number:
                    found.append(
                        {
                            "number": number,
                            "label": f"{number} {heading}",
                            "heading_start": int(row["start"]),
                            "start": int(next_row["end"]),
                        }
                    )
        return found

    def meaningful_preface(text: str, parent_label: str) -> str:
        value = str(text or "").strip()
        if not value:
            return ""
        lines = [line.strip() for line in value.splitlines() if line.strip()]
        label_text = str(parent_label or "").strip()
        if len(lines) <= 3:
            compact = re.sub(r"\s+", "", "".join(lines))
            if label_text and label_text in compact and len(compact) <= len(label_text) + 8:
                return ""
            if re.fullmatch(r"\d+", compact):
                return ""
        return value if len(value) >= 80 else ""

    def split_numbered_subsections(section: dict[str, Any]) -> list[dict[str, Any]]:
        text = str(section.get("translation") or "").strip()
        headings = numbered_subheadings(text)
        if not headings:
            return []

        pieces: list[dict[str, Any]] = []
        parent_label = str(section.get("label") or "章节")
        preface = meaningful_preface(text[: int(headings[0]["heading_start"])], parent_label)
        if preface:
            pieces.append(
                {
                    **section,
                    "key": f"{section.get('key') or 'section'}_overview",
                    "label": f"{parent_label}：概览",
                    "translation": preface,
                }
            )
        for index, item in enumerate(headings):
            next_start = int(headings[index + 1]["heading_start"]) if index + 1 < len(headings) else len(text)
            body = text[int(item["start"]) : next_start].strip()
            if len(body) < 20:
                continue
            number_key = re.sub(r"\W+", "_", str(item["number"])).strip("_")
            pieces.append(
                {
                    **section,
                    "key": f"{section.get('key') or 'section'}_{number_key}",
                    "label": str(item["label"]),
                    "translation": body,
                }
            )
        return pieces

    def expand_numbered_sections(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
        expanded: list[dict[str, Any]] = []
        for section in sections:
            children = split_numbered_subsections(section)
            if children:
                expanded.extend(children)
            else:
                expanded.append(section)
        return expanded

    def split_translated_text(text: str) -> list[dict[str, Any]]:
        text = re.sub(r"\n{3,}", "\n\n", str(text or "").strip())
        if not text:
            return []
        heading_patterns: list[tuple[str, str, re.Pattern[str]]] = [
            ("abstract", "摘要", re.compile(r"^\s*摘要\s*$")),
            ("introduction", "引言", re.compile(r"^\s*(?:\d+(?:\.\d+)*\s*)?引言\s*$")),
            ("results_discussion", "结果与讨论", re.compile(r"^\s*(?:\d+(?:\.\d+)*\s*)?结果[与和及&]\s*讨论\s*$")),
            ("results", "结果", re.compile(r"^\s*(?:\d+(?:\.\d+)*\s*)?结果\s*$")),
            ("discussion", "讨论", re.compile(r"^\s*(?:\d+(?:\.\d+)*\s*)?讨论\s*$")),
            ("methods", "方法/实验部分", re.compile(r"^\s*(?:\d+(?:\.\d+)*\s*)?(?:方法|实验部分|实验方法|材料与方法|材料和方法)\s*$")),
            ("conclusion", "结论", re.compile(r"^\s*(?:\d+(?:\.\d+)*\s*)?结论\s*$")),
            ("references", "参考文献", re.compile(r"^\s*(?:参考文献|References|Bibliography)\s*$", re.I)),
        ]
        found: list[dict[str, Any]] = []
        cursor = 0
        for raw_line in text.splitlines(keepends=True):
            line_start = cursor
            line_end = cursor + len(raw_line)
            cursor = line_end
            line = raw_line.strip()
            if not line or len(line) > 60:
                continue
            for key, label, pattern in heading_patterns:
                if pattern.match(line):
                    if found and found[-1]["key"] == key and line_start - int(found[-1]["heading_start"]) < 200:
                        break
                    found.append({"key": key, "label": label, "heading_start": line_start, "start": line_end})
                    break
        if not found:
            return []

        sections: list[dict[str, Any]] = []
        first_heading_start = int(found[0]["heading_start"])
        front_matter = text[:first_heading_start].strip()
        if len(front_matter) >= 80:
            sections.append(
                {
                    "key": "front_matter",
                    "label": "题录信息",
                    "translation": front_matter,
                    "chunk_count": 0,
                    "translated_chunks": 0,
                }
            )
        for index, item in enumerate(found):
            next_start = int(found[index + 1]["heading_start"]) if index + 1 < len(found) else len(text)
            body = text[int(item["start"]) : next_start].strip()
            if len(body) < 20:
                continue
            sections.append(
                {
                    "key": str(item["key"]),
                    "label": str(item["label"]),
                    "translation": body,
                    "chunk_count": 0,
                    "translated_chunks": 0,
                }
            )
        if len(sections) < 2:
            return []
        return expand_numbered_sections(sections)

    sections = cached.get("translation_sections")
    if isinstance(sections, list):
        normalized: list[dict[str, Any]] = []
        for index, section in enumerate(sections, start=1):
            if not isinstance(section, dict):
                continue
            translation = str(section.get("translation") or "").strip()
            if not translation:
                continue
            normalized.append(
                {
                    "key": str(section.get("key") or f"section_{index}"),
                    "label": str(section.get("label") or f"章节 {index}"),
                    "translation": translation,
                    "chunk_count": int(section.get("chunk_count") or 0),
                    "translated_chunks": int(section.get("translated_chunks") or 0),
                }
            )
        if normalized:
            if len(normalized) == 1:
                split_sections = split_translated_text(normalized[0]["translation"])
                if split_sections:
                    return split_sections
            return expand_numbered_sections(normalized)
    text = str(cached.get("translation_text") or "").strip()
    if not text:
        return []
    split_sections = split_translated_text(text)
    if split_sections:
        return split_sections
    parts = re.split(r"\n(?=##\s+)", text)
    parsed: list[dict[str, Any]] = []
    for index, part in enumerate(parts, start=1):
        part = part.strip()
        if not part:
            continue
        heading_match = re.match(r"##\s+(.+?)\n+(.*)", part, flags=re.S)
        if heading_match:
            label = heading_match.group(1).strip()
            body = heading_match.group(2).strip()
        else:
            label = "全文"
            body = part
        parsed.append(
            {
                "key": f"legacy_{index}",
                "label": label,
                "translation": body,
                "chunk_count": 0,
                "translated_chunks": 0,
            }
        )
    return expand_numbered_sections(parsed)


def translation_sections_with_outline(paper_id: str, cached_sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    try:
        outline = load_translation_outline(paper_id)
    except Exception:
        outline = []
    if not outline:
        return cached_sections

    def section_number(value: Any) -> str:
        match = re.match(r"^\s*(\d+\.\d+(?:\.\d+)*)\b", str(value or "").strip())
        return match.group(1) if match else ""

    cached_by_key: dict[str, int] = {}
    cached_by_number: dict[str, int] = {}
    cached_by_label: dict[str, int] = {}
    for index, section in enumerate(cached_sections):
        key = str(section.get("key") or "")
        label = str(section.get("label") or "").strip()
        number = section_number(label)
        if key and key not in cached_by_key:
            cached_by_key[key] = index
        if number and number not in cached_by_number:
            cached_by_number[number] = index
        if label and label not in cached_by_label:
            cached_by_label[label] = index

    merged: list[dict[str, Any]] = []
    used: set[int] = set()

    for index, section in enumerate(cached_sections):
        if str(section.get("key") or "") == "front_matter":
            merged.append(section)
            used.add(index)

    for index, item in enumerate(outline, start=1):
        key = str(item.get("key") or f"outline_{index}")
        label = str(item.get("label") or "").strip()
        number = section_number(label)
        cached_index = cached_by_key.get(key)
        if cached_index is None and number:
            cached_index = cached_by_number.get(number)
        if cached_index is None:
            cached_index = cached_by_label.get(label)

        if cached_index is not None and cached_index not in used:
            cached = cached_sections[cached_index]
            used.add(cached_index)
            cached_chunk_count = int(cached.get("chunk_count") or item.get("chunk_count") or 0)
            cached_translated_chunks = int(cached.get("translated_chunks") or 0)
            if cached.get("translation") and cached_chunk_count and cached_translated_chunks == 0:
                cached_translated_chunks = cached_chunk_count
            merged.append(
                {
                    **cached,
                    "key": str(cached.get("key") or key),
                    "label": str(cached.get("label") or item.get("label") or f"章节 {index}"),
                    "chunk_count": cached_chunk_count,
                    "translated_chunks": cached_translated_chunks,
                    "pending": False,
                }
            )
        else:
            merged.append(
                {
                    "key": key,
                    "label": str(item.get("label") or f"章节 {index}"),
                    "translation": "",
                    "chunk_count": int(item.get("chunk_count") or 0),
                    "translated_chunks": 0,
                    "pending": True,
                }
            )

    merged_keys = {str(item.get("key") or "") for item in merged if item.get("key")}
    merged_numbers = {section_number(item.get("label")) for item in merged if section_number(item.get("label"))}
    for index, section in enumerate(cached_sections):
        if index in used:
            continue
        key = str(section.get("key") or "")
        number = section_number(section.get("label"))
        if key and key in merged_keys:
            continue
        if number and number in merged_numbers:
            continue
        merged.append(section)
    return merged


def translation_version(text: str) -> str:
    return hashlib.sha1(str(text or "").encode("utf-8", errors="ignore")).hexdigest()[:12]


def now_label() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ai_chats_dir() -> Path:
    path = get_settings().library_dir / "ai_chats"
    path.mkdir(parents=True, exist_ok=True)
    return path


def ai_chat_path(chat_id: str) -> Path:
    safe_id = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(chat_id or "").strip()) or "chat"
    return ai_chats_dir() / f"{safe_id}.json"


def save_ai_chat(chat: dict[str, Any]) -> None:
    chat["updated_at"] = now_label()
    ai_chat_path(str(chat["chat_id"])).write_text(json.dumps(chat, ensure_ascii=False, indent=2), encoding="utf-8")


def load_ai_chat(chat_id: str) -> dict[str, Any]:
    path = ai_chat_path(chat_id)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def create_ai_chat(scope: str, title: str = "", paper_id: str = "", paper_ids: list[str] | None = None) -> dict[str, Any]:
    chat = {
        "chat_id": uuid.uuid4().hex,
        "scope": scope,
        "paper_id": paper_id,
        "paper_ids": paper_ids or [],
        "title": title.strip() or "新对话",
        "messages": [],
        "created_at": now_label(),
        "updated_at": now_label(),
    }
    save_ai_chat(chat)
    return chat


def list_ai_chats(scope: str | None = None, paper_id: str | None = None) -> list[dict[str, Any]]:
    chats: list[dict[str, Any]] = []
    for path in ai_chats_dir().glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        if scope and data.get("scope") != scope:
            continue
        if paper_id and data.get("paper_id") != paper_id:
            continue
        chats.append(data)
    return sorted(chats, key=lambda item: str(item.get("updated_at") or ""), reverse=True)


def append_ai_message(chat_id: str, role: str, content: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    chat = load_ai_chat(chat_id)
    if not chat:
        return {}
    message = {
        "role": role,
        "content": content,
        "created_at": now_label(),
    }
    if data is not None:
        message["data"] = data
    chat.setdefault("messages", []).append(message)
    if role == "user" and (not chat.get("title") or chat.get("title") == "新对话"):
        chat["title"] = compact_text(content, 34)
    save_ai_chat(chat)
    return chat


def delete_ai_chat(chat_id: str) -> None:
    ai_chat_path(chat_id).unlink(missing_ok=True)


def rename_ai_chat(chat_id: str, title: str) -> bool:
    chat = load_ai_chat(chat_id)
    if not chat:
        return False
    cleaned = compact_text(str(title or "").strip(), 80)
    chat["title"] = cleaned or chat.get("title") or "新对话"
    save_ai_chat(chat)
    return True


def ai_job_id(scope: str, chat_id: str) -> str:
    return f"ai_{scope}_{chat_id}"


def format_paper_ai_answer(data: dict[str, Any]) -> str:
    answer = str(data.get("answer") or data.get("raw_response") or "没有得到有效回答。")
    evidence = data.get("evidence") or []
    uncertainty = str(data.get("uncertainty") or "").strip()
    next_reading = data.get("suggested_next_reading") or []
    extra_parts = []
    if evidence:
        extra_parts.append("依据：" + "；".join(str(item) for item in evidence if item))
    if uncertainty:
        extra_parts.append("不确定处：" + uncertainty)
    if next_reading:
        extra_parts.append("建议继续阅读：" + "；".join(str(item) for item in next_reading if item))
    return answer if not extra_parts else answer + "\n\n" + "\n".join(extra_parts)


def ai_task_panel(job_id: str, label: str) -> dict[str, Any]:
    status = read_task_status(job_id)
    if not status:
        return {}
    is_active = status.get("status") in {"running", "cancelling"}
    css_class = "status-running" if is_active else "status-done"
    progress = float(status.get("progress") or 0)
    st.markdown(
        f"""
        <div class="{css_class}">
          <strong>{escape_html(label)}：</strong>{escape_html(status.get("message") or "")}
          <span class="muted"> | {escape_html(status.get("status") or "")}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(min(max(progress, 0), 1))
    cols = st.columns([1, 1, 1, 4])
    with cols[0]:
        st.caption(f"{int(progress * 100)}%")
    with cols[1]:
        if is_active and st.button("刷新进度", key=f"refresh_{job_id}"):
            refresh()
        elif not is_active and st.button("清除提示", key=f"clear_{job_id}"):
            clear_task(job_id)
            refresh()
    with cols[2]:
        if is_active:
            disabled = bool(status.get("cancel_requested"))
            if st.button("停止生成", disabled=disabled, key=f"cancel_{job_id}"):
                request_cancel_task(job_id)
                refresh()
    return status


def render_ai_messages(messages: list[dict[str, Any]], height: int = 380, empty_text: str = "还没有对话。") -> None:
    with st.container(height=height, border=True):
        if not messages:
            st.info(empty_text)
        for item in messages:
            is_user = item.get("role") == "user"
            role = "你" if is_user else "AI"
            bg = "#fff8bd" if is_user else "#fffef7"
            content = escape_html(item.get("content") or "").replace("\n", "<br>")
            st.markdown(
                f"""
                <div class="assistant-card" style="background:{bg};">
                  <strong>{role}</strong>
                  <div class="assistant-answer">{content}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            data = item.get("data") if isinstance(item.get("data"), dict) else {}
            if not is_user and data:
                evidence = data.get("evidence") or []
                related = data.get("related_papers") or []
                uncertainty = str(data.get("uncertainty") or "").strip()
                next_reading = data.get("suggested_next_reading") or []
                if evidence:
                    st.markdown("**依据**")
                    for ev in evidence:
                        if isinstance(ev, dict):
                            st.markdown(
                                f"""
                                <div class="assistant-evidence">
                                  <strong>{escape_html(ev.get("title") or ev.get("paper_id") or "文献")}</strong><br>
                                  {escape_html(ev.get("support") or "")}
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )
                        else:
                            st.markdown(f"- {escape_html(ev)}")
                if related:
                    with st.expander("相关文献"):
                        st.dataframe(pd.DataFrame(related), use_container_width=True, hide_index=True)
                if uncertainty:
                    st.warning(f"不确定处：{uncertainty}")
                if next_reading:
                    st.caption("建议继续阅读：" + "；".join(str(x) for x in next_reading if x))


def translation_preferences_path() -> Path:
    path = get_settings().library_dir / "translation_preferences.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_translation_preferences() -> dict[str, Any]:
    defaults = {
        "font_size": 17,
        "line_height": 1.82,
        "font_family": "Microsoft YaHei",
        "text_color": "#111827",
        "highlight_color": "#fff39c",
    }
    path = translation_preferences_path()
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            defaults.update({key: value for key, value in saved.items() if value not in {None, ""}})
        except Exception:
            pass
    return defaults


def save_translation_preferences(prefs: dict[str, Any]) -> None:
    translation_preferences_path().write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")


def ui_preferences_path() -> Path:
    path = get_settings().library_dir / "ui_preferences.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_ui_preferences() -> dict[str, Any]:
    path = ui_preferences_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_ui_preferences(prefs: dict[str, Any]) -> None:
    ui_preferences_path().write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")


def get_ui_preference(key: str, default: Any = None) -> Any:
    return load_ui_preferences().get(key, default)


def set_ui_preference(key: str, value: Any) -> None:
    prefs = load_ui_preferences()
    prefs[key] = value
    save_ui_preferences(prefs)


def saved_column_order(table_key: str, columns: list[str], fixed_first: list[str] | None = None) -> list[str]:
    fixed_first = fixed_first or []
    prefs = load_ui_preferences()
    saved = prefs.get("column_orders", {}).get(table_key, [])
    ordered = [col for col in fixed_first if col in columns]
    ordered.extend([col for col in saved if col in columns and col not in ordered])
    ordered.extend([col for col in columns if col not in ordered])
    return ordered


def apply_column_order(df: pd.DataFrame, table_key: str, fixed_first: list[str] | None = None) -> pd.DataFrame:
    return df[saved_column_order(table_key, list(df.columns), fixed_first=fixed_first)]


def render_column_order_controls(table_key: str, columns: list[str], label: str, fixed_first: list[str] | None = None) -> None:
    fixed_first = fixed_first or []
    movable_columns = [col for col in columns if col not in fixed_first]
    if not movable_columns:
        return
    current = saved_column_order(table_key, columns, fixed_first=fixed_first)
    current_movable = [col for col in current if col in movable_columns]
    order_df = pd.DataFrame(
        {
            "顺序": list(range(1, len(current_movable) + 1)),
            "列名": current_movable,
        }
    )
    with st.expander(f"{label}列顺序设置", expanded=False):
        edited = st.data_editor(
            order_df,
            use_container_width=True,
            hide_index=True,
            disabled=["列名"],
            num_rows="fixed",
            key=f"column_order_{table_key}",
        )
        col_save, col_reset = st.columns([1, 1])
        with col_save:
            if st.button("保存列顺序", key=f"save_column_order_{table_key}"):
                sorted_rows = edited.copy()
                sorted_rows["顺序"] = pd.to_numeric(sorted_rows["顺序"], errors="coerce").fillna(9999)
                sorted_rows = sorted_rows.sort_values(["顺序", "列名"])
                prefs = load_ui_preferences()
                prefs.setdefault("column_orders", {})[table_key] = sorted_rows["列名"].astype(str).tolist()
                save_ui_preferences(prefs)
                st.success("列顺序已保存。切换页面后会继续沿用。")
                refresh()
        with col_reset:
            if st.button("恢复默认列顺序", key=f"reset_column_order_{table_key}"):
                prefs = load_ui_preferences()
                prefs.setdefault("column_orders", {}).pop(table_key, None)
                save_ui_preferences(prefs)
                st.success("已恢复默认列顺序。")
                refresh()
        st.caption("拖动表头只是临时显示；如果想跨页面保留顺序，请在这里调整“顺序”数字并保存。")


def reset_translation_preference_widgets(defaults: dict[str, Any], widget_keys: dict[str, str], message_key: str) -> None:
    save_translation_preferences(defaults)
    for pref_key, widget_key in widget_keys.items():
        st.session_state[widget_key] = defaults[pref_key]
    st.session_state[message_key] = "已恢复系统默认，并保存为以后打开全文翻译时的默认设置。"


def sidebar_navigation() -> str:
    st.sidebar.title(APP_NAME)
    st.sidebar.caption("local literature workspace")
    brand_img = dog_img_html(index=0)
    if brand_img:
        st.sidebar.markdown(f'<div class="brand-dog">{brand_img}</div>', unsafe_allow_html=True)
    return st.sidebar.radio(
        "页面",
        ["导入文献", "文献库", "文献详情", "AI 助手", "综述编写", "文献矩阵", "设置"],
        label_visibility="collapsed",
    )


def preserve_cross_page_state() -> None:
    for key in ["selected_paper_id", "detail_active_tab"]:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


def task_banner() -> None:
    status = read_task_status("import")
    if not status:
        return
    progress = float(status.get("progress") or 0)
    is_active = status.get("status") in {"running", "cancelling"}
    css_class = "status-running" if is_active else "status-done"
    st.markdown(
        f"""
        <div class="{css_class}">
          <strong>导入任务：</strong>{escape_html(status.get("label") or "")}
          <span class="muted"> | {escape_html(status.get("step") or "")}: {escape_html(status.get("message") or "")}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(min(max(progress, 0), 1))
    cols = st.columns([1, 1, 1, 4])
    with cols[0]:
        st.caption(f"{int(progress * 100)}%")
    with cols[1]:
        if is_active and st.button("刷新进度", key="refresh_import_task"):
            refresh()
        elif not is_active and st.button("清除任务提示", key="clear_import_task"):
            clear_task("import")
            refresh()
    with cols[2]:
        if is_active:
            disabled = bool(status.get("cancel_requested"))
            if st.button("取消导入", disabled=disabled, key="cancel_import_task"):
                request_cancel_task("import")
                refresh()


def progress_reporter(prefix: str, progress, status_box, detail_box, base: float, span: float):
    step_weights = {
        "start": 0.04,
        "text": 0.16,
        "metadata": 0.28,
        "copy": 0.38,
        "process": 0.46,
        "sections": 0.56,
        "summary": 0.70,
        "figures": 0.84,
        "matrix": 0.94,
        "done": 1.0,
    }

    def callback(step: str, message: str) -> None:
        value = min(1.0, base + span * step_weights.get(step, 0.5))
        progress.progress(value)
        status_box.info(f"{prefix}：{message}")
        detail_box.caption(f"当前步骤：{step}")

    return callback


def _run_upload_job(
    temp_files: list[tuple[str, str]],
    enable_llm: bool,
    process_now: bool,
    group_name: str,
    auto_translate: bool = False,
) -> None:
    total = len(temp_files)
    start_task("import", total=total, label="上传批量导入")
    results: list[dict[str, str]] = []
    weights = {
        "start": 0.04,
        "text": 0.16,
        "metadata": 0.28,
        "copy": 0.38,
        "process": 0.46,
        "sections": 0.56,
        "summary": 0.70,
        "figures": 0.84,
        "matrix": 0.86 if auto_translate else 0.94,
        "done": 0.90 if auto_translate else 1.0,
    }
    try:
        for idx, (original_name, temp_path) in enumerate(temp_files, start=1):
            path = Path(temp_path)
            if is_cancel_requested("import"):
                for _, remaining_path in temp_files[idx - 1 :]:
                    Path(remaining_path).unlink(missing_ok=True)
                write_task_status("import", results=results)
                finish_task("import", status="cancelled", message=f"已取消：已处理 {idx - 1}/{total}")
                return

            def callback(step: str, message: str, *, _idx: int = idx, _name: str = original_name) -> None:
                progress = ((_idx - 1) + weights.get(step, 0.5)) / max(total, 1)
                status = "cancelling" if is_cancel_requested("import") else "running"
                write_task_status(
                    "import",
                    status=status,
                    current=_idx,
                    total=total,
                    progress=progress,
                    step=step,
                    message=f"{_name} | {message}",
                )

            try:
                result = import_pdf(
                    path,
                    process_now=process_now,
                    enable_llm=enable_llm,
                    group_name=group_name,
                    progress_callback=callback,
                )
                if auto_translate and process_now and get_settings().openai_api_key:
                    def translate_callback(done: int, translate_total: int, message: str, *, _idx: int = idx, _name: str = original_name) -> None:
                        sub_progress = done / max(translate_total, 1)
                        progress = ((_idx - 1) + 0.90 + 0.10 * sub_progress) / max(total, 1)
                        write_task_status(
                            "import",
                            status="cancelling" if is_cancel_requested("import") else "running",
                            current=_idx,
                            total=total,
                            progress=progress,
                            step="translate",
                            message=f"{_name} | {message}",
                        )

                    try:
                        translate_paper_full_text(
                            result.paper_id,
                            force=False,
                            progress_callback=translate_callback,
                            cancel_checker=lambda: is_cancel_requested("import"),
                        )
                    except Exception as exc:
                        log_step(result.paper_id, "auto_translate", "warning", str(exc))
                results.append({"file": original_name, "status": "success", "paper_id": result.paper_id, "message": ""})
            except Exception as exc:
                results.append({"file": original_name, "status": "failed", "paper_id": "", "message": str(exc)})
            finally:
                path.unlink(missing_ok=True)
                write_task_status("import", results=results)
            if is_cancel_requested("import"):
                finish_task("import", status="cancelled", message=f"已取消：已处理 {idx}/{total}")
                return
        finish_task("import", status="done", message=f"完成：{len([r for r in results if r['status'] == 'success'])}/{total}")
    except Exception as exc:
        finish_task("import", status="failed", message=str(exc))


def incoming_pdf_records(pdfs: list[Path]) -> list[dict[str, Any]]:
    imported_rows = fetch_all("SELECT paper_id, original_filename, stored_path, title FROM papers")
    by_name: dict[str, list[dict[str, Any]]] = {}
    for row in imported_rows:
        name = str(row.get("original_filename") or "")
        if name:
            by_name.setdefault(name.lower(), []).append(row)

    records: list[dict[str, Any]] = []
    for path in pdfs:
        try:
            size = path.stat().st_size
        except OSError:
            size = None
        matches = by_name.get(path.name.lower(), [])
        status = "待导入"
        imported = False
        matched_paper_id = ""
        matched_title = ""
        if matches:
            exact_size_match = False
            for row in matches:
                stored_path = Path(str(row.get("stored_path") or ""))
                try:
                    stored_size = stored_path.stat().st_size if stored_path.exists() else None
                except OSError:
                    stored_size = None
                if size is not None and stored_size == size:
                    exact_size_match = True
                    matched_paper_id = str(row.get("paper_id") or "")
                    matched_title = str(row.get("title") or "")
                    break
            if exact_size_match or all(not row.get("stored_path") for row in matches):
                imported = True
                status = "已导入，跳过"
                if not matched_paper_id and matches:
                    matched_paper_id = str(matches[0].get("paper_id") or "")
                    matched_title = str(matches[0].get("title") or "")
            else:
                status = "同名但大小不同，仍待导入"

        records.append(
            {
                "path": path,
                "文件名": path.name,
                "大小MB": round((size or 0) / 1024 / 1024, 2),
                "状态": status,
                "已导入": imported,
                "匹配paper_id": matched_paper_id,
                "匹配标题": matched_title,
            }
        )
    return records


def pending_incoming_pdfs(pdfs: list[Path] | None = None) -> list[Path]:
    records = incoming_pdf_records(pdfs if pdfs is not None else find_incoming_pdfs())
    return [record["path"] for record in records if not record["已导入"]]


def _run_incoming_job(
    enable_llm: bool,
    process_now: bool,
    group_name: str,
    pdfs: list[str] | None = None,
    auto_translate: bool = False,
) -> None:
    pdf_paths = [Path(path) for path in pdfs] if pdfs is not None else pending_incoming_pdfs()
    pdf_paths = [path for path in pdf_paths if path.exists() and path.suffix.lower() == ".pdf"]
    pdf_paths = pending_incoming_pdfs(pdf_paths)
    pdfs = pdf_paths
    total = len(pdfs)
    start_task("import", total=total, label="incoming_papers 扫描导入")
    if total == 0:
        finish_task("import", status="done", message="没有新的待导入 PDF")
        return
    results: list[dict[str, str]] = []
    weights = {
        "start": 0.04,
        "text": 0.16,
        "metadata": 0.28,
        "copy": 0.38,
        "process": 0.46,
        "sections": 0.56,
        "summary": 0.70,
        "figures": 0.84,
        "matrix": 0.86 if auto_translate else 0.94,
        "done": 0.90 if auto_translate else 1.0,
    }

    def incoming_callback(idx: int, count: int, path: Path, step: str, message: str) -> None:
        progress = ((idx - 1) + weights.get(step, 0.5)) / max(count, 1)
        status = "cancelling" if is_cancel_requested("import") else "running"
        write_task_status(
            "import",
            status=status,
            current=idx,
            total=count,
            progress=progress,
            step=step,
            message=f"{path.name} | {message}",
        )

    try:
        for idx, pdf_path in enumerate(pdfs, start=1):
            if is_cancel_requested("import"):
                write_task_status("import", results=results)
                finish_task("import", status="cancelled", message=f"已取消：已处理 {idx - 1}/{total}")
                return

            def callback(step: str, message: str, *, _idx: int = idx, _total: int = total, _path: Path = pdf_path) -> None:
                incoming_callback(_idx, _total, _path, step, message)

            try:
                result = import_pdf(
                    pdf_path,
                    process_now=process_now,
                    enable_llm=enable_llm,
                    group_name=group_name,
                    progress_callback=callback,
                )
                if auto_translate and process_now and get_settings().openai_api_key:
                    def translate_callback(done: int, translate_total: int, message: str, *, _idx: int = idx, _total: int = total, _path: Path = pdf_path) -> None:
                        sub_progress = done / max(translate_total, 1)
                        progress = ((_idx - 1) + 0.90 + 0.10 * sub_progress) / max(_total, 1)
                        write_task_status(
                            "import",
                            status="cancelling" if is_cancel_requested("import") else "running",
                            current=_idx,
                            total=_total,
                            progress=progress,
                            step="translate",
                            message=f"{_path.name} | {message}",
                        )

                    try:
                        translate_paper_full_text(
                            result.paper_id,
                            force=False,
                            progress_callback=translate_callback,
                            cancel_checker=lambda: is_cancel_requested("import"),
                        )
                    except Exception as exc:
                        log_step(result.paper_id, "auto_translate", "warning", str(exc))
                results.append({"file": str(pdf_path), "status": "success", "paper_id": result.paper_id, "message": ""})
            except Exception as exc:
                results.append({"file": str(pdf_path), "status": "failed", "paper_id": "", "message": str(exc)})
            finally:
                write_task_status("import", results=results)

            if is_cancel_requested("import"):
                finish_task("import", status="cancelled", message=f"已取消：已处理 {idx}/{total}")
                return
        finish_task("import", status="done", message=f"完成：{len(results)}/{total}")
    except Exception as exc:
        finish_task("import", status="failed", message=str(exc))


def start_background_import(
    temp_files: list[tuple[str, str]],
    enable_llm: bool,
    process_now: bool,
    group_name: str,
    auto_translate: bool = False,
) -> None:
    thread = threading.Thread(
        target=_run_upload_job,
        args=(temp_files, enable_llm, process_now, group_name, auto_translate),
        daemon=True,
    )
    thread.start()


def start_background_incoming(
    enable_llm: bool,
    process_now: bool,
    group_name: str,
    pdfs: list[Path] | None = None,
    auto_translate: bool = False,
) -> None:
    pdf_args = [str(path) for path in pdfs] if pdfs is not None else None
    thread = threading.Thread(
        target=_run_incoming_job,
        args=(enable_llm, process_now, group_name, pdf_args, auto_translate),
        daemon=True,
    )
    thread.start()


def translation_job_id(paper_id: str) -> str:
    return f"translate_{paper_id}"


def _run_translation_job(paper_id: str, force: bool) -> None:
    job_id = translation_job_id(paper_id)

    def callback(index: int, total: int, message: str) -> None:
        progress = index / max(total, 1)
        write_task_status(
            job_id,
            current=index,
            total=total,
            progress=progress,
            step="translate",
            message=message,
            status="cancelling" if is_cancel_requested(job_id) else "running",
        )

    try:
        start_task(job_id, total=0, label="全文中文翻译")
        result = translate_paper_full_text(
            paper_id,
            force=force,
            progress_callback=callback,
            cancel_checker=lambda: is_cancel_requested(job_id),
        )
        if result.get("status") == "cancelled" or is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="翻译已取消，已保存已完成部分")
        else:
            finish_task(job_id, status="done", message="全文翻译完成")
    except Exception as exc:
        finish_task(job_id, status="failed", message=str(exc))


def start_background_translation(paper_id: str, force: bool) -> None:
    clear_task(translation_job_id(paper_id))
    thread = threading.Thread(target=_run_translation_job, args=(paper_id, force), daemon=True)
    thread.start()


def translation_task_panel(paper_id: str) -> None:
    job_id = translation_job_id(paper_id)
    status = read_task_status(job_id)
    if not status:
        return
    is_active = status.get("status") in {"running", "cancelling"}
    css_class = "status-running" if is_active else "status-done"
    progress = float(status.get("progress") or 0)
    st.markdown(
        f"""
        <div class="{css_class}">
          <strong>全文翻译任务：</strong>{escape_html(status.get("message") or "")}
          <span class="muted"> | {escape_html(status.get("status") or "")}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(min(max(progress, 0), 1))
    cols = st.columns([1, 1, 1, 4])
    with cols[0]:
        st.caption(f"{int(progress * 100)}%")
    with cols[1]:
        if is_active and st.button("刷新翻译进度", key=f"refresh_translate_{paper_id}"):
            refresh()
        elif not is_active and st.button("清除翻译提示", key=f"clear_translate_{paper_id}"):
            clear_task(job_id)
            refresh()
    with cols[2]:
        if is_active:
            disabled = bool(status.get("cancel_requested"))
            if st.button("取消翻译", disabled=disabled, key=f"cancel_translate_{paper_id}"):
                request_cancel_task(job_id)
                refresh()


def review_job_id() -> str:
    return "review_generation"


def _run_review_job(
    step: str,
    workflow_id: str,
    topic: str,
    review_type: str,
    paper_ids: list[str],
    extra_instruction: str,
    evidence: dict[str, Any] | None = None,
    outline: dict[str, Any] | None = None,
    draft_text: str = "",
) -> None:
    job_id = review_job_id()
    labels = {
        "evidence": "综述证据整理",
        "outline": "综述大纲生成",
        "outline_relink": "大纲文献重识别",
        "draft": "综述草稿撰写",
        "audit": "Nature 风格检查",
    }
    def cancel_if_requested(progress: float, message: str) -> bool:
        if not is_cancel_requested(job_id):
            return False
        current = read_task_status(job_id)
        if current.get("status") == "cancelled":
            write_task_status(job_id, progress=progress, message=message)
        else:
            finish_task(job_id, status="cancelled", message=message, progress=progress)
        return True

    try:
        start_task(job_id, total=1, label=labels.get(step, "综述生成"))
        write_task_status(
            job_id,
            progress=0.08,
            step=step,
            message="正在准备所选文献和上下文",
            workflow_id=workflow_id,
            topic=topic,
            review_type=review_type,
            paper_ids=paper_ids,
        )
        if cancel_if_requested(0.08, "已停止综述任务"):
            return
        write_task_status(
            job_id,
            progress=0.22,
            step=step,
            message="正在整理综述输入材料",
            status="cancelling" if is_cancel_requested(job_id) else "running",
        )
        if cancel_if_requested(0.22, "已停止综述任务"):
            return
        write_task_status(
            job_id,
            progress=0.42,
            step=step,
            message="正在调用大模型",
            status="cancelling" if is_cancel_requested(job_id) else "running",
        )
        if step == "evidence":
            result = build_evidence_table(topic, paper_ids, extra_instruction)
        elif step == "outline":
            result = build_review_outline(topic, review_type, paper_ids, evidence=evidence, extra_instruction=extra_instruction)
        elif step == "outline_relink":
            if not outline:
                raise ValueError("请先生成或编辑大纲")
            result = relink_review_outline(
                topic,
                review_type,
                paper_ids,
                outline=outline,
                evidence=evidence,
                extra_instruction=extra_instruction,
            )
        elif step == "draft":
            outline = outline or build_review_outline(topic, review_type, paper_ids, evidence=evidence, extra_instruction=extra_instruction)
            result = draft_review_from_outline(
                topic,
                review_type,
                paper_ids,
                outline=outline,
                evidence=evidence,
                extra_instruction=extra_instruction,
            )
        elif step == "audit":
            result = audit_review_nature_style(draft_text, outline)
        else:
            raise ValueError(f"未知综述步骤：{step}")
        if cancel_if_requested(0.86, "已停止，未写入本次综述结果"):
            return
        write_task_status(
            job_id,
            progress=0.92,
            step=step,
            message="正在保存综述结果",
            status="running",
        )
        review_step = "outline" if step == "outline_relink" else step
        write_task_status(job_id, progress=1, step=step, message="完成", result=result, review_step=review_step, workflow_id=workflow_id)
        finish_task(job_id, status="done", message=f"{labels.get(step, '综述生成')}完成")
    except Exception as exc:
        finish_task(job_id, status="failed", message=str(exc))


def start_background_review_job(
    step: str,
    workflow_id: str,
    topic: str,
    review_type: str,
    paper_ids: list[str],
    extra_instruction: str,
    evidence: dict[str, Any] | None = None,
    outline: dict[str, Any] | None = None,
    draft_text: str = "",
) -> None:
    clear_task(review_job_id())
    thread = threading.Thread(
        target=_run_review_job,
        args=(step, workflow_id, topic, review_type, paper_ids, extra_instruction, evidence, outline, draft_text),
        daemon=True,
    )
    thread.start()


def review_task_panel() -> dict[str, Any]:
    status = read_task_status(review_job_id())
    if not status:
        return {}
    is_active = status.get("status") in {"running", "cancelling"}
    css_class = "status-running" if is_active else "status-done"
    progress = float(status.get("progress") or 0)
    st.markdown(
        f"""
        <div class="{css_class}">
          <strong>综述生成任务：</strong>{escape_html(status.get("label") or "")}
          <span class="muted"> | {escape_html(status.get("message") or "")}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(min(max(progress, 0), 1))
    cols = st.columns([1, 1, 1, 3])
    with cols[0]:
        st.caption(f"{int(progress * 100)}%")
    with cols[1]:
        if is_active and st.button("刷新综述任务", key="refresh_review_job"):
            refresh()
        elif not is_active and st.button("清除综述任务", key="clear_review_job"):
            clear_task(review_job_id())
            refresh()
    with cols[2]:
        if is_active:
            disabled = bool(status.get("cancel_requested"))
            if st.button("停止综述任务", disabled=disabled, key="cancel_review_job"):
                cancel_task_now(review_job_id(), "已取消综述任务。本次 AI 返回后会被丢弃。")
                refresh()
    with cols[3]:
        if is_active and status.get("cancel_requested"):
            st.caption("正在取消：当前 AI 请求返回后会停止并丢弃本次结果。")
    return status


def review_workflow_id(paper_ids: list[str], topic: str, review_type: str) -> str:
    payload = json.dumps(
        {"paper_ids": paper_ids, "topic": topic or "", "review_type": review_type or ""},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def review_workflow_state_path(workflow_id: str) -> Path:
    path = review_dir() / f"workflow_{workflow_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_review_workflow_state(workflow_id: str) -> dict[str, Any]:
    path = review_workflow_state_path(workflow_id)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_review_workflow_state(workflow_id: str, state: dict[str, Any]) -> None:
    serializable = {
        key: value
        for key, value in state.items()
        if key in {"workflow_id", "workflow_key", "topic", "review_type", "paper_ids", "evidence", "outline", "draft", "audit"}
    }
    review_workflow_state_path(workflow_id).write_text(
        json.dumps(serializable, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _review_visible_payload(data: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in data.items() if key not in {"prompt", "raw_response", "sources"}}


def _render_review_list(title: str, values: Any) -> None:
    if not values:
        return
    st.markdown(f"**{title}**")
    if isinstance(values, list):
        for item in values:
            st.markdown(f"- {escape_html(item)}")
    else:
        st.write(values)


def _render_review_raw(data: dict[str, Any], label: str) -> None:
    with st.expander(f"{label}：原始 JSON / 调用追踪"):
        st.json(_review_visible_payload(data), expanded=True)
        if data.get("raw_response"):
            raw_text = str(data.get("raw_response") or "")
            raw_key = hashlib.sha1(f"{label}:raw:{raw_text[:200]}".encode("utf-8")).hexdigest()[:12]
            st.text_area("大模型原始输出", raw_text, height=180, key=f"review_raw_{raw_key}")
        if data.get("prompt"):
            prompt_text = str(data.get("prompt") or "")
            prompt_key = hashlib.sha1(f"{label}:prompt:{prompt_text[:200]}".encode("utf-8")).hexdigest()[:12]
            st.text_area("原始 prompt", prompt_text, height=220, key=f"review_prompt_{prompt_key}")


def render_evidence_result(data: dict[str, Any] | None) -> None:
    if not data:
        st.info("暂无证据表。点击上方按钮生成后，这里会显示主题簇、证据表和证据空白。")
        return
    if data.get("error"):
        st.error(data.get("error"))
    st.markdown(
        f"""
        <div class="review-box">
          <div class="section-title">证据整理结果</div>
          <p><strong>工作标题：</strong>{escape_html(data.get("working_title") or "未生成")}</p>
          <p><strong>中心问题：</strong>{escape_html(data.get("central_question") or "未生成")}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    clusters = data.get("topic_clusters") or []
    if clusters:
        st.markdown("**主题簇**")
        st.dataframe(pd.DataFrame(clusters), use_container_width=True, hide_index=True)
    evidence_table = data.get("evidence_table") or []
    if evidence_table:
        st.markdown("**证据表**")
        st.dataframe(pd.DataFrame(evidence_table), use_container_width=True, hide_index=True, height=360)
    else:
        st.info("本次输出没有 evidence_table 字段。可以展开原始 JSON 查看模型输出。")
    _render_review_list("证据空白", data.get("evidence_gaps"))
    _render_review_raw(data, "证据整理")


def render_outline_result(data: dict[str, Any] | None) -> None:
    if not data:
        st.info("暂无大纲。可以先生成证据表，再生成大纲。")
        return
    st.markdown(
        f"""
        <div class="review-box">
          <div class="section-title">大纲结果</div>
          <p><strong>标题：</strong>{escape_html(data.get("title") or "未生成")}</p>
          <p><strong>一句话论点：</strong>{escape_html(data.get("one_sentence_argument") or "未生成")}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    outline = data.get("outline") or []
    if outline:
        st.markdown("**结构大纲**")
        st.dataframe(pd.DataFrame(outline), use_container_width=True, hide_index=True, height=360)
    claim_map = data.get("claim_evidence_map") or []
    if claim_map:
        st.markdown("**论点-证据对应**")
        st.dataframe(pd.DataFrame(claim_map), use_container_width=True, hide_index=True, height=280)
    _render_review_list("还缺什么材料", data.get("missing_inputs"))
    _render_review_raw(data, "大纲")


def parse_supporting_refs(value: Any) -> list[int]:
    if isinstance(value, list):
        refs: list[int] = []
        for item in value:
            try:
                refs.append(int(item))
            except Exception:
                continue
        return refs
    return [int(match) for match in re.findall(r"\d+", str(value or ""))]


def editable_outline_from_widgets(outline_data: dict[str, Any], workflow_id: str) -> dict[str, Any]:
    title = st.text_input(
        "大纲标题",
        value=str(outline_data.get("title") or ""),
        key=f"outline_edit_title_{workflow_id}",
    )
    argument = st.text_area(
        "一句话论点",
        value=str(outline_data.get("one_sentence_argument") or ""),
        height=90,
        key=f"outline_edit_argument_{workflow_id}",
    )
    rows = []
    for item in outline_data.get("outline") or []:
        rows.append(
            {
                "heading": item.get("heading") or "",
                "paragraph_job": item.get("paragraph_job") or "",
                "key_message": item.get("key_message") or "",
                "supporting_refs": ", ".join(str(ref) for ref in item.get("supporting_refs") or []),
            }
        )
    edited_rows = st.data_editor(
        pd.DataFrame(rows or [{"heading": "", "paragraph_job": "", "key_message": "", "supporting_refs": ""}]),
        use_container_width=True,
        hide_index=True,
        num_rows="dynamic",
        key=f"outline_edit_table_{workflow_id}",
        column_config={
            "heading": st.column_config.TextColumn("段落标题", width="medium"),
            "paragraph_job": st.column_config.TextColumn("段落任务", help="context/gap/evidence/comparison/limitation/future", width="medium"),
            "key_message": st.column_config.TextColumn("核心信息", width="large"),
            "supporting_refs": st.column_config.TextColumn("对应文献 ref_id", help="例如：1, 2, 4", width="medium"),
        },
    )
    updated_outline = []
    for _, row in edited_rows.iterrows():
        heading = str(row.get("heading") or "").strip()
        key_message = str(row.get("key_message") or "").strip()
        if not heading and not key_message:
            continue
        updated_outline.append(
            {
                "heading": heading,
                "paragraph_job": str(row.get("paragraph_job") or "").strip(),
                "key_message": key_message,
                "supporting_refs": parse_supporting_refs(row.get("supporting_refs")),
            }
        )
    updated = dict(outline_data)
    updated["title"] = title
    updated["one_sentence_argument"] = argument
    updated["outline"] = updated_outline
    return updated


def render_draft_result(data: dict[str, Any] | None) -> None:
    if not data:
        st.info("暂无综述草稿。建议先生成证据表和大纲，再撰写草稿。")
        return
    st.markdown(
        f"""
        <div class="review-box">
          <div class="section-title">综述草稿</div>
          <p><strong>标题：</strong>{escape_html(data.get("title") or "未生成")}</p>
          <p><strong>摘要：</strong>{escape_html(data.get("abstract") or "未生成")}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    markdown = str(data.get("review_markdown") or "").strip()
    if markdown:
        st.markdown(markdown)
    else:
        st.info("本次输出没有 review_markdown 字段。可以展开原始 JSON 查看模型输出。")
    if data.get("review_path") and Path(str(data["review_path"])).exists():
        st.download_button(
            "下载 Markdown",
            data=Path(str(data["review_path"])).read_bytes(),
            file_name=Path(str(data["review_path"])).name,
            mime="text/markdown",
        )
    _render_review_raw(data, "草稿")


def render_audit_result(data: dict[str, Any] | None) -> None:
    if not data:
        st.info("暂无 Nature 风格检查结果。")
        return
    st.markdown(
        f"""
        <div class="review-box">
          <div class="section-title">Nature 风格检查</div>
          <p><strong>总体评价：</strong>{escape_html(data.get("overall_assessment") or "未生成")}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    _render_review_list("论点-证据风险", data.get("claim_evidence_risks"))
    _render_review_list("结构问题", data.get("structure_issues"))
    _render_review_list("过度推断", data.get("overclaiming"))
    _render_review_list("修改计划", data.get("revision_plan"))
    if data.get("revised_abstract"):
        st.markdown("**建议摘要**")
        st.write(data["revised_abstract"])
    _render_review_raw(data, "Nature 风格检查")


def page_import() -> None:
    st.header("导入文献")
    settings = get_settings()
    col_a, col_b = st.columns([1, 1])
    with col_a:
        enable_llm = st.toggle("导入时调用大模型解读", value=bool(settings.openai_api_key))
    with col_b:
        process_now = st.toggle("导入后立即处理全文、组图和矩阵", value=True)
    auto_translate = st.toggle(
        "导入处理完成后自动生成全文翻译",
        value=bool(settings.openai_api_key),
        disabled=not process_now or not bool(settings.openai_api_key),
        help="会在同一个后台导入任务中继续按章节翻译全文；未配置 API Key 时不可用。",
    )
    if not settings.openai_api_key:
        st.caption("未配置 API Key，导入后自动全文翻译暂不可用。")
    st.caption("导入任务会在后台运行。切换页面后，顶部仍会显示当前进度。")

    group_options = list_groups()
    selected_import_group = st.session_state.get("import_target_group")
    if selected_import_group and selected_import_group not in group_options:
        group_options.append(selected_import_group)
    import_group_col, new_group_col = st.columns([1, 1])
    with import_group_col:
        import_group = st.selectbox("导入到分组", group_options, key="import_target_group")
    with new_group_col:
        quick_group = st.text_input("快速新建导入分组", placeholder="例如：锌电池-电解液")
        if st.button("创建并选用分组", disabled=not quick_group.strip()):
            created = create_group(quick_group)
            st.session_state["import_target_group"] = created
            st.success(f"已创建分组：{created}")
            refresh()

    uploaded = st.file_uploader("上传一个或多个 PDF", type=["pdf"], accept_multiple_files=True)
    if uploaded:
        if st.button("根据上传文件名建议分组"):
            suggestions = [
                {
                    "file": file.name,
                    **suggest_group_for_text(file.name),
                }
                for file in uploaded
            ]
            st.session_state["import_group_suggestions"] = suggestions
        if st.session_state.get("import_group_suggestions"):
            st.dataframe(pd.DataFrame(st.session_state["import_group_suggestions"]), use_container_width=True, hide_index=True)
            suggested_groups = [item["group_name"] for item in st.session_state["import_group_suggestions"] if item.get("group_name")]
            if suggested_groups:
                top_suggestion = max(set(suggested_groups), key=suggested_groups.count)
                if st.button(f"采用建议分组：{top_suggestion}"):
                    if top_suggestion not in list_groups():
                        create_group(top_suggestion)
                    st.session_state["import_target_group"] = top_suggestion
                    refresh()
    if uploaded and st.button("开始后台批量导入", type="primary"):
        temp_files: list[tuple[str, str]] = []
        task_temp_dir = get_settings().tasks_dir / "uploads"
        task_temp_dir.mkdir(parents=True, exist_ok=True)
        for file in uploaded:
            suffix = Path(file.name).suffix or ".pdf"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix, dir=task_temp_dir) as tmp:
                tmp.write(file.getbuffer())
                temp_files.append((file.name, tmp.name))
        start_background_import(
            temp_files,
            enable_llm=enable_llm,
            process_now=process_now,
            group_name=import_group,
            auto_translate=auto_translate,
        )
        st.success("后台导入任务已启动，可以切换到其他页面。")
        st.rerun()

    st.divider()
    st.subheader("扫描 incoming_papers")
    st.caption(str(settings.incoming_dir.resolve()))
    incoming_pdfs = find_incoming_pdfs()
    incoming_records = incoming_pdf_records(incoming_pdfs)
    pending_records = [record for record in incoming_records if not record["已导入"]]
    imported_records = [record for record in incoming_records if record["已导入"]]
    pending_pdfs = [record["path"] for record in pending_records]
    st.write(f"当前找到 {len(incoming_pdfs)} 个 PDF；待导入 {len(pending_records)} 个；已导入/跳过 {len(imported_records)} 个")
    if incoming_records:
        with st.expander("查看待导入文件", expanded=bool(pending_records)):
            if pending_records:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "文件名": record["文件名"],
                                "大小MB": record["大小MB"],
                                "状态": record["状态"],
                                "路径": str(record["path"]),
                            }
                            for record in pending_records
                        ]
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.success("incoming_papers 中没有新的待导入 PDF。")
        if imported_records:
            with st.expander("查看已导入/本次会跳过的文件"):
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "文件名": record["文件名"],
                                "状态": record["状态"],
                                "匹配paper_id": record["匹配paper_id"],
                                "匹配标题": record["匹配标题"],
                                "路径": str(record["path"]),
                            }
                            for record in imported_records
                        ]
                    ),
                    use_container_width=True,
                    hide_index=True,
                )

    if pending_pdfs and st.button("根据 incoming 文件名建议分组"):
        suggestions = [
            {
                "file": path.name,
                **suggest_group_for_text(path.name),
            }
            for path in pending_pdfs[:30]
        ]
        st.session_state["incoming_group_suggestions"] = suggestions
    if st.session_state.get("incoming_group_suggestions"):
        st.dataframe(pd.DataFrame(st.session_state["incoming_group_suggestions"]), use_container_width=True, hide_index=True)

    if st.button(
        f"后台导入 {len(pending_pdfs)} 个待导入 PDF",
        disabled=not pending_pdfs,
        type="primary" if pending_pdfs else "secondary",
    ):
        start_background_incoming(
            enable_llm=enable_llm,
            process_now=process_now,
            group_name=import_group,
            pdfs=pending_pdfs,
            auto_translate=auto_translate,
        )
        st.success("incoming 后台导入任务已启动，只会处理待导入 PDF。可以切换到其他页面。")
        st.rerun()

    st.subheader("最近处理日志")
    logs = load_logs()
    if not logs.empty:
        st.dataframe(logs, use_container_width=True, hide_index=True)
    else:
        st.info("暂无日志")


def page_library() -> None:
    st.header("文献库")
    df = load_papers()
    title_task_status = title_translation_task_panel()
    title_task_active = title_task_status.get("status") in {"running", "cancelling"}

    st.markdown('<div class="section-title">分组管理</div>', unsafe_allow_html=True)
    groups = group_summary()
    render_group_cards(groups)

    with st.expander("新建分组", expanded=False):
        col_new_name, col_new_desc, col_new_color, col_new_button = st.columns([1.2, 1.4, 1, 0.8])
        with col_new_name:
            new_group = st.text_input("新建分组名称", placeholder="例如：单细胞-肿瘤微环境")
        with col_new_desc:
            new_desc = st.text_input("分组说明", placeholder="选填")
        with col_new_color:
            new_color = st.selectbox("颜色", GROUP_COLORS, format_func=color_option_label, key="new_group_color")
        with col_new_button:
            st.write("")
            if st.button("创建分组", disabled=not new_group.strip()):
                created = create_group(new_group, new_desc, new_color)
                st.success(f"已创建分组：{created}")
                refresh()

    st.markdown('<div class="section-title">编辑现有分组</div>', unsafe_allow_html=True)
    editable_groups = pd.DataFrame(
        [
            {
                "选择": False,
                "原名称": item.get("group_name") or DEFAULT_GROUP,
                "新名称": item.get("group_name") or DEFAULT_GROUP,
                "说明": item.get("description") or "",
                "颜色": item.get("color") or GROUP_COLORS[0],
                "文献数": int(item.get("paper_count") or 0),
                "默认分组": (item.get("group_name") or DEFAULT_GROUP) == DEFAULT_GROUP,
            }
            for item in groups
        ]
    )
    all_group_options = list_groups()
    delete_target_options = [group for group in all_group_options if group != DEFAULT_GROUP] + [DEFAULT_GROUP]
    render_column_order_controls("group_management", list(editable_groups.columns), "分组编辑表", fixed_first=["选择"])
    editable_groups = apply_column_order(editable_groups, "group_management", fixed_first=["选择"])
    edited_groups = st.data_editor(
        editable_groups,
        use_container_width=True,
        hide_index=True,
        disabled=["原名称", "文献数", "默认分组"],
        column_config={
            "选择": st.column_config.CheckboxColumn("选择", help="勾选后可用下方“删除选中分组”单独删除；保存编辑不需要勾选"),
            "原名称": st.column_config.TextColumn("原名称", width="medium"),
            "新名称": st.column_config.TextColumn("新名称", help="直接编辑名称；默认分组不能重命名", width="medium"),
            "说明": st.column_config.TextColumn("说明", width="large"),
            "颜色": st.column_config.SelectboxColumn("颜色", options=GROUP_COLORS, format_func=color_option_label, width="medium"),
            "文献数": st.column_config.NumberColumn("文献数", width="small"),
            "默认分组": st.column_config.CheckboxColumn("默认分组", width="small"),
        },
        key="group_management_editor",
    )
    selected_group_rows = edited_groups.loc[edited_groups["选择"] == True] if "选择" in edited_groups else pd.DataFrame()
    selected_group_names = [
        normalize_group_name(str(row.get("原名称") or DEFAULT_GROUP))
        for _, row in selected_group_rows.iterrows()
        if normalize_group_name(str(row.get("原名称") or DEFAULT_GROUP)) != DEFAULT_GROUP
    ]

    action_save, action_delete, action_hint = st.columns([1.15, 1.35, 3])
    with action_save:
        confirm_group_save = st.checkbox("确认保存分组编辑", key="confirm_group_save")
        save_group_clicked = st.button("保存分组编辑", disabled=not confirm_group_save, type="primary")
    with action_delete:
        delete_target = st.selectbox("删除后文献移动到", delete_target_options, index=len(delete_target_options) - 1)
        confirm_group_delete = st.checkbox(
            f"确认删除 {len(selected_group_names)} 个分组",
            disabled=not selected_group_names,
            key="confirm_group_delete",
        )
        delete_group_clicked = st.button(
            "删除选中分组",
            disabled=not (selected_group_names and confirm_group_delete),
            type="secondary",
        )
    with action_hint:
        st.caption("保存编辑只保存名称、说明、颜色；删除分组必须先勾选“选择”列，再点击“删除选中分组”。默认分组不会被删除。")

    if save_group_clicked:
        changed = 0
        warnings: list[str] = []
        for _, row in edited_groups.iterrows():
            old_name = normalize_group_name(str(row.get("原名称") or DEFAULT_GROUP))
            new_name = normalize_group_name(str(row.get("新名称") or DEFAULT_GROUP))
            description = str(row.get("说明") or "")
            color = str(row.get("颜色") or GROUP_COLORS[0])

            if old_name == DEFAULT_GROUP:
                update_group_details(DEFAULT_GROUP, description or "默认分组", color)
                if new_name != DEFAULT_GROUP:
                    warnings.append("默认分组不能重命名，只保存了说明/颜色。")
                changed += 1
                continue

            if not new_name.strip():
                warnings.append(f"{old_name} 的新名称为空，已跳过。")
                continue

            if new_name != old_name:
                rename_group(old_name, new_name, description=description, color=color)
                changed += 1
            else:
                update_group_details(old_name, description, color)
                changed += 1

        st.success(f"已保存 {changed} 项分组编辑。")
        for message in warnings:
            st.warning(message)
        refresh()

    if delete_group_clicked:
        deleted = 0
        warnings: list[str] = []
        for group_name in selected_group_names:
            if group_name == DEFAULT_GROUP:
                warnings.append("默认分组不能删除。")
                continue
            target = delete_target if delete_target != group_name else DEFAULT_GROUP
            delete_or_merge_group(group_name, target)
            deleted += 1
        st.success(f"已删除/合并 {deleted} 个分组，组内文献已移动到 {delete_target if delete_target not in selected_group_names else DEFAULT_GROUP}。")
        for message in warnings:
            st.warning(message)
        refresh()

    if df.empty:
        st.info("还没有导入文献。你可以先在上方建立分组，再到“导入文献”页面上传 PDF。")
        return

    st.markdown('<div class="section-title">文献分配</div>', unsafe_allow_html=True)
    group_options = list_groups()
    col_search, col_group, col_assign = st.columns([2, 1, 1])
    with col_search:
        query = st.text_input("搜索标题、作者、关键词、DOI")
    with col_group:
        selected_groups = st.multiselect("按分组筛选", group_options, default=[])
    with col_assign:
        batch_target = st.selectbox("批量移动到", group_options, key="batch_group_target")

    filtered = df.copy()
    if "group_name" not in filtered.columns:
        filtered["group_name"] = DEFAULT_GROUP
    filtered["group_name"] = filtered["group_name"].fillna("").map(normalize_group_name)
    if selected_groups:
        filtered = filtered[filtered["group_name"].isin(selected_groups)]
    if query:
        mask = pd.Series(False, index=filtered.index)
        for col in ["title", "title_cn", "authors", "keywords", "doi", "journal"]:
            if col in filtered:
                mask = mask | filtered[col].fillna("").str.contains(query, case=False, regex=False)
        filtered = filtered[mask]

    missing_title_ids = (
        filtered.loc[filtered["title_cn"].fillna("").map(lambda value: not str(value).strip()), "paper_id"].astype(str).tolist()
        if "title_cn" in filtered.columns and "paper_id" in filtered.columns
        else []
    )
    show_cols = ["paper_id", "group_name", "title_cn", "title", "first_author", "year", "journal", "doi", "processing_status"]
    table = filtered[[c for c in show_cols if c in filtered.columns]].copy()
    if "title_cn" in table:
        table["title_cn"] = table["title_cn"].map(lambda value: wrap_text(value, 34))
    if "title" in table:
        table["title"] = table["title"].map(lambda value: wrap_text(value, 54))
    table.insert(0, "序号", range(1, len(table) + 1))
    table.insert(1, "选择", False)
    render_column_order_controls("library_assignment", list(table.columns), "文献分配表", fixed_first=["序号", "选择"])
    table = apply_column_order(table, "library_assignment", fixed_first=["序号", "选择"])
    edited = st.data_editor(
        table,
        use_container_width=True,
        hide_index=True,
        disabled=[col for col in table.columns if col not in {"选择", "group_name"}],
        column_config={
            "选择": st.column_config.CheckboxColumn("选择", help="勾选后，下方移动/翻译/删除按钮都会作用于这批文献"),
            "序号": st.column_config.NumberColumn("序号", width="small"),
            "group_name": st.column_config.SelectboxColumn("分组", options=group_options, required=True, width="medium"),
            "title_cn": st.column_config.TextColumn("中文标题", width="large"),
            "title": st.column_config.TextColumn("英文标题", width="large"),
            "paper_id": st.column_config.TextColumn("paper_id", width="medium"),
        },
        row_height=82,
        key="library_assignment_editor",
    )

    selected_ids = edited.loc[edited["选择"] == True, "paper_id"].astype(str).tolist() if "选择" in edited else []
    st.caption(
        f"已选择 {len(selected_ids)} 篇。当前筛选结果中有 {len(missing_title_ids)} 篇缺少中文标题；"
        "选中文献后可移动、重译中文标题或删除。"
    )
    col1, col2, col3, col4 = st.columns([1, 1, 1.25, 1.6])
    with col1:
        confirm = st.checkbox(f"确认删除 {len(selected_ids)} 篇", disabled=not selected_ids)
    with col2:
        if st.button("移动选中文献", disabled=not selected_ids):
            for paper_id in selected_ids:
                update_paper_group(str(paper_id), batch_target)
            st.success(f"已移动 {len(selected_ids)} 篇文献到 {batch_target}")
            refresh()
    with col3:
        if st.button(
            "后台翻译选中文献标题",
            disabled=not (selected_ids and get_settings().openai_api_key) or title_task_active,
        ):
            start_background_title_translation([str(paper_id) for paper_id in selected_ids])
            st.success("中文标题翻译已在后台启动，可以切换到其他页面。")
            refresh()
    with col4:
        if st.button(
            "后台补译空白中文标题",
            disabled=not (missing_title_ids and get_settings().openai_api_key) or title_task_active,
            type="primary",
        ):
            start_background_title_translation(missing_title_ids)
            st.success("中文标题补译已在后台启动，可以切换到其他页面。")
            refresh()

    col_delete, col_hint = st.columns([1.6, 2.6])
    with col_delete:
        if st.button("删除勾选文献和对应文件", disabled=not (selected_ids and confirm), type="primary"):
            for paper_id in selected_ids:
                delete_paper(str(paper_id), delete_files=True)
            st.success(f"已删除 {len(selected_ids)} 篇文献及对应 PDF/衍生文件")
            refresh()
    with col_hint:
        if not get_settings().openai_api_key:
            st.warning("未配置 OPENAI_API_KEY，暂时不能自动翻译中文标题。")

    if st.button("保存分组修改并移动 PDF"):
        changes = 0
        original_groups = dict(zip(table["paper_id"].astype(str), table["group_name"].fillna("").map(normalize_group_name)))
        for _, row in edited.iterrows():
            paper_id = str(row["paper_id"])
            group_name = normalize_group_name(str(row.get("group_name") or DEFAULT_GROUP))
            if group_name != original_groups.get(paper_id, DEFAULT_GROUP):
                update_paper_group(paper_id, group_name)
                changes += 1
        st.success(f"已更新 {changes} 篇文献的分组和 PDF 位置")
        refresh()

    with st.expander("显示文件路径"):
        path_cols = ["paper_id", "group_name", "stored_path"]
        st.dataframe(filtered[[c for c in path_cols if c in filtered.columns]], use_container_width=True, hide_index=True)


def remember_paper_selection(persistent_key: str, widget_key: str) -> None:
    selected = st.session_state.get(widget_key)
    if selected:
        st.session_state[persistent_key] = str(selected)


def paper_selector(label: str = "选择文献", key: str = "selected_paper_id") -> str | None:
    papers = load_papers()
    if papers.empty:
        st.info("还没有导入文献。")
        return None
    options = {
        " | ".join(
            [
                str(row.get("group_name") or DEFAULT_GROUP),
                str(row.get("year") or "Unknown"),
                str(row.get("first_author") or "Unknown"),
                str(row.get("journal") or "Unknown journal"),
                str(row.get("title_cn") or "未翻译中文标题"),
                compact_text(str(row.get("title") or row.get("paper_id") or ""), 92),
            ]
        ): row["paper_id"]
        for _, row in papers.iterrows()
    }
    id_to_label = {str(paper_id): label_text for label_text, paper_id in options.items()}
    paper_ids = list(id_to_label.keys())
    remembered_id = str(st.session_state.get(key) or "")
    if remembered_id not in id_to_label:
        remembered_id = paper_ids[0]
        st.session_state[key] = remembered_id
    widget_key = f"{key}_widget"
    if str(st.session_state.get(widget_key) or "") not in id_to_label:
        st.session_state[widget_key] = remembered_id
    selected_id = st.selectbox(
        label,
        paper_ids,
        format_func=lambda value: id_to_label.get(str(value), str(value)),
        key=widget_key,
        on_change=remember_paper_selection,
        args=(key, widget_key),
    )
    st.session_state[key] = str(selected_id)
    return str(selected_id)


def display_figures(
    figures: list[dict[str, Any]],
    key_prefix: str,
    columns_per_row: int = 2,
    default_width: int = 640,
    max_width: int = 980,
) -> None:
    saved_width_raw = get_ui_preference("figure_preview_width", default_width)
    try:
        saved_width = int(saved_width_raw)
    except Exception:
        saved_width = default_width
    min_width = 520
    saved_width = min(max(saved_width, min_width), max_width)
    slider_key = f"{key_prefix}_image_width"
    image_width = st.slider("高清预览宽度", min_width, max_width, saved_width, 40, key=slider_key)
    if image_width != saved_width:
        set_ui_preference("figure_preview_width", int(image_width))
        st.caption("高清预览宽度已保存为默认值。")
    if not figures:
        st.info("暂无可显示组图。")
        return
    for start in range(0, len(figures), columns_per_row):
        row_figures = figures[start : start + columns_per_row]
        cols = st.columns(columns_per_row)
        for col, fig in zip(cols, row_figures):
            if fig is None:
                continue
            with col.container(border=True):
                st.markdown(f"### {fig.get('figure_label') or 'Figure'}")
                st.caption(f"Page {fig.get('page_number')}")
                image_path = fig.get("image_path")
                if image_path and Path(image_path).exists():
                    path = Path(image_path)
                    display_height = 620
                    natural_width = 0
                    natural_height = 0
                    try:
                        from PIL import Image

                        with Image.open(path) as image:
                            natural_width, natural_height = image.size
                        if natural_width:
                            display_height = min(1100, max(360, int(natural_height * image_width / natural_width) + 58))
                    except Exception:
                        pass
                    st.caption(
                        f"原图分辨率：{natural_width} × {natural_height}px。"
                        "预览区域可横向滚动；若仍觉得糊，请下载原图或重新识别组图。"
                    )
                    figure_html = f"""
                    <!doctype html>
                    <html>
                    <head>
                      <meta charset="utf-8" />
                      <style>
                        body {{
                          margin: 0;
                          background: #fffef7;
                          font-family: Microsoft YaHei, Arial, sans-serif;
                        }}
                        .frame {{
                          overflow: auto;
                          border: 3px solid #1f2933;
                          border-radius: 6px;
                          background: #fff;
                          padding: 10px;
                          max-height: {display_height - 16}px;
                        }}
                        img {{
                          display: block;
                          width: {image_width}px;
                          max-width: none;
                          height: auto;
                          image-rendering: auto;
                        }}
                      </style>
                    </head>
                    <body>
                      <div class="frame">
                        <img src="{image_data_uri(path)}" alt="{escape_html(fig.get('figure_label') or 'Figure')}">
                      </div>
                    </body>
                    </html>
                    """
                    components.html(figure_html, height=display_height, scrolling=False)
                    st.download_button(
                        "下载高清原图",
                        data=path.read_bytes(),
                        file_name=path.name,
                        mime="image/png",
                        key=f"download_{key_prefix}_{fig.get('figure_id') or path.stem}",
                    )
                st.write(fig.get("caption") or "未识别到图注")
                if fig.get("llm_interpretation"):
                    st.json(read_json_or_raw(fig["llm_interpretation"]), expanded=False)


def reextract_figures_for_paper(paper: dict[str, Any], enable_llm: bool = True) -> int:
    paper_id = str(paper.get("paper_id") or "")
    pdf_path = Path(str(paper.get("stored_path") or ""))
    if not paper_id or not pdf_path.exists():
        raise FileNotFoundError("PDF 文件不存在，无法重新识别组图。")
    bundle = extract_pdf_text(str(pdf_path), paper_id=paper_id)
    figures = extract_figures(pdf_path, paper_id, bundle.pages, enable_llm=enable_llm)
    build_figure_board(paper_id, str(paper.get("title") or paper_id), figures)
    return len(figures)


def paper_action_job_id(action: str, paper_id: str) -> str:
    safe_paper_id = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(paper_id or "").strip())
    return f"{action}_{safe_paper_id}"


def paper_action_task_panel(job_id: str, label: str) -> dict[str, Any]:
    status = read_task_status(job_id)
    if not status:
        return {}
    is_active = status.get("status") in {"running", "cancelling"}
    css_class = "status-running" if is_active else "status-done"
    progress = float(status.get("progress") or 0)
    st.markdown(
        f"""
        <div class="{css_class}">
          <strong>{escape_html(label)}：</strong>{escape_html(status.get("message") or "")}
          <span class="muted"> | {escape_html(status.get("status") or "")}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(min(max(progress, 0), 1))
    cols = st.columns([1, 1, 1, 4])
    with cols[0]:
        st.caption(f"{int(progress * 100)}%")
    with cols[1]:
        if is_active and st.button("刷新进度", key=f"refresh_{job_id}"):
            refresh()
        elif not is_active and st.button("清除提示", key=f"clear_{job_id}"):
            clear_task(job_id)
            st.cache_data.clear()
            refresh()
    with cols[2]:
        if is_active:
            disabled = bool(status.get("cancel_requested"))
            if st.button("停止任务", disabled=disabled, key=f"cancel_{job_id}"):
                request_cancel_task(job_id)
                refresh()
    with cols[3]:
        if is_active and status.get("cancel_requested"):
            st.caption("正在取消：当前步骤结束后会停止。")
    return status


def _run_reprocess_paper_job(paper_id: str, enable_llm: bool) -> None:
    job_id = paper_action_job_id("reprocess", paper_id)
    weights = {
        "process": 0.08,
        "sections": 0.25,
        "summary": 0.48,
        "figures": 0.72,
        "matrix": 0.9,
        "done": 1.0,
    }

    def callback(step: str, message: str) -> None:
        write_task_status(
            job_id,
            status="cancelling" if is_cancel_requested(job_id) else "running",
            current=1,
            total=1,
            progress=weights.get(step, 0.5),
            step=step,
            message=message,
        )

    try:
        start_task(job_id, total=1, label="重新处理本文献")
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止重新处理", progress=0.05)
            return
        process_paper(paper_id, enable_llm=enable_llm, progress_callback=callback)
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止重新处理", progress=float(read_task_status(job_id).get("progress") or 0))
            return
        finish_task(job_id, status="done", message="重新处理完成")
    except Exception as exc:
        finish_task(job_id, status="failed", message=str(exc))


def start_background_reprocess_paper(paper_id: str, enable_llm: bool) -> None:
    job_id = paper_action_job_id("reprocess", paper_id)
    clear_task(job_id)
    thread = threading.Thread(target=_run_reprocess_paper_job, args=(paper_id, enable_llm), daemon=True)
    thread.start()


def _run_figure_reextract_job(paper_id: str, enable_llm: bool) -> None:
    job_id = paper_action_job_id("figures", paper_id)
    try:
        start_task(job_id, total=1, label="重新识别组图")
        write_task_status(job_id, current=1, total=1, progress=0.18, step="load", message="正在读取文献信息")
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止组图识别", progress=0.18)
            return
        paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
        if not paper:
            raise ValueError("未找到文献")
        write_task_status(
            job_id,
            status="cancelling" if is_cancel_requested(job_id) else "running",
            progress=0.42,
            step="figures",
            message="正在重新识别组图和图注",
        )
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止组图识别", progress=0.42)
            return
        count = reextract_figures_for_paper(paper, enable_llm=enable_llm)
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止，未继续处理组图", progress=0.88)
            return
        write_task_status(job_id, progress=0.95, step="save", message=f"已识别 {count} 张组图")
        finish_task(job_id, status="done", message=f"已重新识别 {count} 张组图")
    except Exception as exc:
        finish_task(job_id, status="failed", message=str(exc))


def start_background_figure_reextract(paper_id: str, enable_llm: bool) -> None:
    job_id = paper_action_job_id("figures", paper_id)
    clear_task(job_id)
    thread = threading.Thread(target=_run_figure_reextract_job, args=(paper_id, enable_llm), daemon=True)
    thread.start()


def build_paper_chat_context(
    paper_id: str,
    paper: dict[str, Any],
    summary: dict[str, Any],
    matrix: dict[str, Any],
    cached_translation: dict[str, Any],
) -> str:
    section_row = fetch_one("SELECT * FROM sections WHERE paper_id = ?", (paper_id,)) or {}
    full_text = read_text_file(section_row.get("full_text_path"), max_chars=18000)
    figure_rows = fetch_all(
        "SELECT figure_label, page_number, caption, llm_interpretation FROM figures WHERE paper_id = ? ORDER BY page_number ASC",
        (paper_id,),
    )
    context = {
        "paper": {
            "title": paper.get("title"),
            "authors": paper.get("authors"),
            "year": paper.get("year"),
            "journal": paper.get("journal"),
            "doi": paper.get("doi"),
            "abstract": paper.get("abstract"),
            "keywords": paper.get("keywords"),
        },
        "summary": summary,
        "matrix": matrix,
        "sections": {
            "abstract": section_row.get("abstract"),
            "introduction": compact_text(str(section_row.get("introduction") or ""), 3500),
            "methods": compact_text(str(section_row.get("methods") or ""), 3500),
            "results": compact_text(str(section_row.get("results") or ""), 3500),
            "discussion": compact_text(str(section_row.get("discussion") or ""), 3500),
            "conclusion": compact_text(str(section_row.get("conclusion") or ""), 2500),
        },
        "full_text_excerpt": compact_text(full_text, 12000),
        "translation_excerpt": compact_text(str(cached_translation.get("translation_text") or ""), 12000),
        "figures": [
            {
                "figure_label": row.get("figure_label"),
                "page_number": row.get("page_number"),
                "caption": row.get("caption"),
                "interpretation": read_json_or_raw(row.get("llm_interpretation") or "") if row.get("llm_interpretation") else "",
            }
            for row in figure_rows[:12]
        ],
    }
    return json.dumps(context, ensure_ascii=False)


def ask_paper_ai(
    paper_id: str,
    paper: dict[str, Any],
    summary: dict[str, Any],
    matrix: dict[str, Any],
    cached_translation: dict[str, Any],
    history: list[dict[str, str]],
    question: str,
) -> dict[str, Any]:
    context = build_paper_chat_context(paper_id, paper, summary, matrix, cached_translation)
    recent_history = history[-8:]
    prompt = f"""
你是严谨的论文阅读答疑助手。请只基于给定论文材料回答中文问题。

要求：
1. 不要编造论文中没有的信息。
2. 如果材料不足，明确说“根据当前已提取内容无法判断”，并说明还需要看论文哪一部分。
3. 回答要面向中文科研人员，尽量解释术语、方法、图和结论之间的关系。
4. 如果问题涉及图，请优先使用 figures 中的图注和解释。
5. 输出必须是合法 JSON，不要输出 Markdown 代码块。

输出 JSON：
{{
  "answer": "中文回答",
  "evidence": ["依据1", "依据2"],
  "uncertainty": "不确定或材料不足之处",
  "suggested_next_reading": ["建议继续看哪里"]
}}

论文材料：
{context}

最近对话：
{json.dumps(recent_history, ensure_ascii=False)}

用户问题：
{question}
""".strip()
    result = LLMClient().complete_json(prompt, temperature=0.2)
    data = result.parsed_json or {}
    if not data:
        data = {"answer": result.raw_response or "没有得到有效回答。", "evidence": [], "uncertainty": ""}
    return data


def _run_paper_ai_job(chat_id: str, paper_id: str, question: str) -> None:
    job_id = ai_job_id("paper", chat_id)
    try:
        start_task(job_id, total=1, label="单篇文献 AI 答疑")
        write_task_status(job_id, progress=0.12, step="load", message="正在读取本文献材料")
        paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
        if not paper:
            raise ValueError("未找到文献")
        summary_row = fetch_one("SELECT * FROM summaries WHERE paper_id = ?", (paper_id,)) or {}
        summary = parse_summary_json_value(summary_row.get("summary_json"))
        if not summary and summary_row.get("raw_response"):
            summary = parse_summary_json_value(summary_row.get("raw_response"))
        matrix = fetch_one("SELECT * FROM matrix WHERE paper_id = ?", (paper_id,)) or {}
        cached_translation = load_translation(paper_id)
        chat = load_ai_chat(chat_id)
        history = chat.get("messages", []) if chat else []
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止生成", progress=0.2)
            return
        write_task_status(job_id, progress=0.38, step="context", message="正在整理正文、图注和矩阵字段")
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止生成", progress=0.38)
            return
        write_task_status(job_id, progress=0.68, step="llm", message="正在调用 AI 生成回答")
        data = ask_paper_ai(paper_id, paper, summary, matrix, cached_translation, history, question)
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止，未写入本次回答", progress=0.85)
            return
        write_task_status(job_id, progress=0.92, step="save", message="正在保存回答")
        append_ai_message(chat_id, "assistant", format_paper_ai_answer(data), data)
        finish_task(job_id, status="done", message="回答已完成", progress=1)
    except Exception as exc:
        finish_task(job_id, status="failed", message=str(exc), progress=float(read_task_status(job_id).get("progress") or 0))


def start_background_paper_ai(chat_id: str, paper_id: str, question: str) -> None:
    job_id = ai_job_id("paper", chat_id)
    clear_task(job_id)
    thread = threading.Thread(target=_run_paper_ai_job, args=(chat_id, paper_id, question), daemon=True)
    thread.start()


def render_paper_chat_panel(
    paper_id: str,
    paper: dict[str, Any],
    summary: dict[str, Any],
    matrix: dict[str, Any],
    cached_translation: dict[str, Any],
) -> None:
    st.markdown('<div class="section-title">AI 文献答疑</div>', unsafe_allow_html=True)
    st.caption("可询问这篇论文的机制、实验设计、图注、结果含义、局限性和与你课题的关系。AI 只会基于当前已提取的论文内容回答。")
    active_key = f"active_paper_chat_{paper_id}"
    chats = list_ai_chats(scope="paper", paper_id=paper_id)
    if not chats:
        chat = create_ai_chat("paper", title=str(paper.get("title") or "本文献问答")[:42], paper_id=paper_id)
        chats = [chat]
        st.session_state[active_key] = chat["chat_id"]

    active_chat_id = st.session_state.get(active_key)
    if active_chat_id not in {chat.get("chat_id") for chat in chats}:
        active_chat_id = chats[0]["chat_id"]
        st.session_state[active_key] = active_chat_id

    ctrl_new, ctrl_select, ctrl_delete = st.columns([1, 3, 1])
    with ctrl_new:
        if st.button("新建本文对话", key=f"new_paper_chat_{paper_id}"):
            chat = create_ai_chat("paper", title="本文献新对话", paper_id=paper_id)
            st.session_state[active_key] = chat["chat_id"]
            refresh()
    labels = {
        f"{chat.get('title') or '未命名对话'} | {chat.get('updated_at') or ''}": chat["chat_id"]
        for chat in chats
    }
    with ctrl_select:
        selected_label = st.selectbox(
            "历史对话",
            list(labels.keys()),
            index=list(labels.values()).index(active_chat_id) if active_chat_id in labels.values() else 0,
            key=f"paper_chat_select_{paper_id}",
        )
        active_chat_id = labels[selected_label]
        st.session_state[active_key] = active_chat_id
    with ctrl_delete:
        if st.button("删除对话", key=f"delete_paper_chat_{paper_id}", disabled=len(chats) <= 1):
            delete_ai_chat(active_chat_id)
            remaining = list_ai_chats(scope="paper", paper_id=paper_id)
            st.session_state[active_key] = remaining[0]["chat_id"] if remaining else create_ai_chat("paper", "本文献问答", paper_id)["chat_id"]
            refresh()

    chat = load_ai_chat(active_chat_id)
    rename_col1, rename_col2 = st.columns([3, 1])
    with rename_col1:
        renamed_title = st.text_input(
            "本文对话名称",
            value=str(chat.get("title") or "本文献问答"),
            key=f"paper_chat_rename_{paper_id}_{active_chat_id}",
        )
    with rename_col2:
        st.write("")
        if st.button("保存名称", key=f"save_paper_chat_name_{paper_id}_{active_chat_id}"):
            if rename_ai_chat(active_chat_id, renamed_title):
                st.success("对话名称已更新")
                refresh()
            else:
                st.error("未找到这条对话，无法改名")

    messages = chat.get("messages", []) if chat else []
    job_id = ai_job_id("paper", active_chat_id)
    task_status = ai_task_panel(job_id, "AI 文献答疑任务")
    is_running = task_status.get("status") in {"running", "cancelling"}

    render_ai_messages(
        messages,
        height=340,
        empty_text="还没有提问。可以从“这篇文章的核心创新是什么？”或“Figure 1 说明了什么？”开始。",
    )

    with st.form(f"paper_chat_form_{paper_id}_{active_chat_id}", clear_on_submit=True):
        question = st.text_area(
            "向 AI 提问",
            placeholder="例如：这篇论文为什么强调 (002) 晶面？Figure 1 和核心结论有什么关系？",
            height=92,
        )
        submitted = st.form_submit_button("后台提问", type="primary", disabled=is_running)

    if submitted:
        if not question.strip():
            st.warning("请先输入问题。")
        elif not get_settings().openai_api_key:
            st.error("未配置 OPENAI_API_KEY，无法调用 AI。请到“设置”页面填写 API Key。")
        else:
            append_ai_message(active_chat_id, "user", question.strip())
            start_background_paper_ai(active_chat_id, paper_id, question.strip())
            st.success("已启动后台回答，可以切换页面。")
            refresh()


def page_detail() -> None:
    st.header("文献详情")
    paper_id = paper_selector()
    if not paper_id:
        return

    paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
    summary_row = fetch_one("SELECT * FROM summaries WHERE paper_id = ?", (paper_id,)) or {}
    matrix = fetch_one("SELECT * FROM matrix WHERE paper_id = ?", (paper_id,)) or {}
    figures = fetch_all("SELECT * FROM figures WHERE paper_id = ? ORDER BY page_number ASC", (paper_id,))
    if not paper:
        st.error("未找到文献")
        return
    summary = parse_summary_json_value(summary_row.get("summary_json"))
    if not summary and summary_row.get("raw_response"):
        summary = parse_summary_json_value(summary_row.get("raw_response"))
    title_cn = str(matrix.get("title_cn") or extract_title_cn_from_payload(summary) or "").strip()
    title_cn_html = f'<div class="detail-title-cn">中文标题：{escape_html(title_cn)}</div>' if title_cn else ""

    col1, col2 = st.columns([2, 1])
    with col1:
        st.markdown(
            f"""
              <div class="detail-hero">
              <div class="detail-title">{escape_html(paper.get("title") or "Untitled")}</div>
              {title_cn_html}
              <div class="meta-grid">
                <div class="meta-item"><div class="meta-label">作者</div><div class="meta-value">{escape_html(paper.get("authors") or "Unknown")}</div></div>
                <div class="meta-item"><div class="meta-label">期刊 / 年份</div><div class="meta-value">{escape_html(paper.get("journal") or "Unknown")} / {escape_html(paper.get("year") or "Unknown")}</div></div>
                <div class="meta-item"><div class="meta-label">DOI</div><div class="meta-value">{escape_html(paper.get("doi") or "Unknown")}</div></div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.code(paper.get("stored_path") or "")
    with col2:
        st.markdown('<div class="section-title">处理状态</div>', unsafe_allow_html=True)
        st.metric("状态", paper.get("processing_status") or "unknown", label_visibility="collapsed")
        enable_llm = st.toggle("重新处理时调用大模型", value=bool(get_settings().openai_api_key))
        reprocess_job = paper_action_job_id("reprocess", paper_id)
        reprocess_status = paper_action_task_panel(reprocess_job, "重新处理任务")
        reprocess_active = reprocess_status.get("status") in {"running", "cancelling"}
        if st.button("后台重新处理本文献", disabled=reprocess_active):
            start_background_reprocess_paper(paper_id, enable_llm=enable_llm)
            st.success("已启动后台重新处理，可以切换页面。")
            refresh()

        with st.expander("删除本文献"):
            confirm = st.checkbox("确认删除本文献的数据库记录、PDF 和衍生文件", key=f"delete_confirm_{paper_id}")
            if st.button("删除本文献", disabled=not confirm, key=f"delete_button_{paper_id}"):
                delete_paper(paper_id, delete_files=True)
                st.success("已删除")
                refresh()

    st.markdown('<div class="detail-nav">', unsafe_allow_html=True)
    detail_view = st.radio(
        "详情模块",
        ["中文解读", "全文翻译", "矩阵字段", "处理日志"],
        key="detail_active_tab",
        horizontal=True,
        label_visibility="collapsed",
    )
    st.markdown("</div>", unsafe_allow_html=True)

    if detail_view == "中文解读":
        if summary:
            st.json(summary, expanded=False)
            st.markdown(f"**一句话总结：** {summary.get('one_sentence_summary', '')}")
            st.markdown(f"**Take-home message：** {summary.get('take_home_message', '')}")
        else:
            st.info("暂无中文解读。")

    elif detail_view == "全文翻译":
        translation_task_panel(paper_id)
        status = read_task_status(translation_job_id(paper_id))
        is_active = status.get("status") in {"running", "cancelling"}
        col_t1, col_t2 = st.columns([1, 3])
        with col_t1:
            force = st.checkbox("重新翻译并覆盖已有译文", value=False, key=f"force_translate_{paper_id}")
            if st.button("开始后台全文翻译", type="primary", disabled=is_active, key=f"start_translate_{paper_id}"):
                start_background_translation(paper_id, force=force)
                st.success("全文翻译已在后台启动，可以切换到其他页面。")
                refresh()
        with col_t2:
            st.caption("翻译会保存到 library/translations。切换页面不会重新开始；需要查看最新进度时点刷新。")
        cached = load_translation(paper_id)
        pref = load_translation_preferences()
        font_key = f"translation_font_size_{paper_id}"
        line_key = f"translation_line_height_{paper_id}"
        family_key = f"translation_font_family_{paper_id}"
        text_color_key = f"translation_text_color_{paper_id}"
        highlight_color_key = f"translation_highlight_color_{paper_id}"
        if font_key not in st.session_state:
            st.session_state[font_key] = int(pref.get("font_size") or 17)
        if line_key not in st.session_state:
            st.session_state[line_key] = float(pref.get("line_height") or 1.82)
        if family_key not in st.session_state:
            st.session_state[family_key] = str(pref.get("font_family") or "Microsoft YaHei")
        if text_color_key not in st.session_state:
            st.session_state[text_color_key] = str(pref.get("text_color") or "#111827")
        if highlight_color_key not in st.session_state:
            st.session_state[highlight_color_key] = str(pref.get("highlight_color") or "#fff39c")

        with st.container(border=True):
            st.markdown("**阅读排版设置**")
            ctrl_font, ctrl_line, ctrl_family = st.columns(3)
            with ctrl_font:
                font_size = st.slider("中文字号", min_value=14, max_value=24, step=1, key=font_key)
            with ctrl_line:
                line_height = st.slider("行距", min_value=1.35, max_value=2.40, step=0.05, key=line_key)
            with ctrl_family:
                font_options = ["Microsoft YaHei", "SimSun", "KaiTi", "Arial"]
                if st.session_state[family_key] not in font_options:
                    st.session_state[family_key] = "Microsoft YaHei"
                font_family = st.selectbox("字体", font_options, key=family_key)
            color_ctrl1, color_ctrl2, color_hint = st.columns([1, 1, 2])
            with color_ctrl1:
                text_color = st.color_picker("批注文字色", key=text_color_key)
            with color_ctrl2:
                highlight_color = st.color_picker("高光色", key=highlight_color_key)
            with color_hint:
                st.caption("这两个颜色用于下方译文工具栏的“应用文字色”和“高光”。")
            pref_col1, pref_col2 = st.columns([1, 1])
            with pref_col1:
                if st.button("保存为默认阅读设置", key=f"save_translation_pref_{paper_id}"):
                    save_translation_preferences(
                        {
                            "font_size": font_size,
                            "line_height": line_height,
                            "font_family": font_family,
                            "text_color": text_color,
                            "highlight_color": highlight_color,
                        }
                    )
                    st.success("已保存。以后打开全文翻译会自动沿用。")
            with pref_col2:
                defaults = {
                    "font_size": 17,
                    "line_height": 1.82,
                    "font_family": "Microsoft YaHei",
                    "text_color": "#111827",
                    "highlight_color": "#fff39c",
                }
                reset_message_key = f"reset_translation_pref_message_{paper_id}"
                st.button(
                    "恢复系统默认",
                    key=f"reset_translation_pref_{paper_id}",
                    on_click=reset_translation_preference_widgets,
                    args=(
                        defaults,
                        {
                            "font_size": font_key,
                            "line_height": line_key,
                            "font_family": family_key,
                            "text_color": text_color_key,
                            "highlight_color": highlight_color_key,
                        },
                        reset_message_key,
                    ),
                )
            reset_message = st.session_state.pop(f"reset_translation_pref_message_{paper_id}", None)
            if reset_message:
                st.success(reset_message)
            st.caption("排版设置会影响下方译文阅读区域。富文本编辑内容和阅读位置会自动保留在本机浏览器。")

        reading_panel_height = 720
        panel_total_height = reading_panel_height + 140
        notes_height = 260
        figures_panel_height = panel_total_height
        left_reading, right_figures = st.columns([1.25, 1], gap="large")
        with left_reading:
            st.markdown('<div class="section-title">全文中文翻译</div>', unsafe_allow_html=True)
            cached_translation_sections = translation_sections_from_cache(cached)
            translation_sections = translation_sections_with_outline(paper_id, cached_translation_sections)
            if translation_sections:
                if cached.get("status") == "cancelled":
                    st.warning("这是一份已取消任务留下的部分译文。可以重新翻译并覆盖。")
                elif cached.get("status") == "running":
                    st.warning("翻译任务曾中途保存，下面显示的是目前已完成的章节/片段。")
                if len(cached_translation_sections) == 1 and cached_translation_sections[0].get("key") in {"full_text", "legacy_1"}:
                    st.warning(
                        "当前缓存仍是旧的全文译文，没有拆出章节。点击下面按钮会重新按 Abstract、Introduction、Results 等章节识别并覆盖旧译文。"
                    )
                    if st.button("按章节重新翻译并覆盖旧译文", disabled=is_active, key=f"retranslate_by_sections_{paper_id}"):
                        start_background_translation(paper_id, force=True)
                        st.success("已启动按章节重新翻译。完成后会按摘要、引言、方法、结果等章节显示。")
                        refresh()
                translated_chunks = int(cached.get("translated_chunks") or 0)
                chunk_count = int(cached.get("chunk_count") or 0)
                if chunk_count:
                    done_sections = sum(1 for section in translation_sections if not section.get("pending"))
                    st.caption(
                        f"已翻译 {translated_chunks}/{chunk_count} 个片段；"
                        f"导航已按全文识别出 {len(translation_sections)} 个章节/小节，其中 {done_sections} 个已有译文。"
                    )
                section_labels = [
                    f"{idx}. {section['label']}"
                    + (
                        f"（{section.get('translated_chunks', 0)}/{section.get('chunk_count', 0)}）"
                        if section.get("chunk_count")
                        else ""
                    )
                    + (" · 待翻译" if section.get("pending") else "")
                    for idx, section in enumerate(translation_sections, start=1)
                ]
                nav_key = f"translation_section_nav_{paper_id}"
                if len(section_labels) > 6:
                    selected_section_label = st.selectbox(
                        "章节导航（含 2.1 / 2.2 等二级标题）",
                        section_labels,
                        key=nav_key,
                    )
                else:
                    selected_section_label = st.radio(
                        "章节导航（含二级标题）",
                        section_labels,
                        horizontal=True,
                        key=nav_key,
                    )
                selected_index = section_labels.index(selected_section_label)
                current_section = translation_sections[selected_index]
                st.markdown(
                    f"""
                    <div class="review-box" style="margin:0.8rem 0 0.9rem 0;">
                      <div class="section-title">{escape_html(current_section.get("label") or "章节")}</div>
                      <p class="muted">当前显示第 {selected_index + 1}/{len(translation_sections)} 个章节。每个章节的编辑、滚动位置和高光会单独保存。</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if current_section.get("pending"):
                    st.info("这个章节已经从论文全文中识别出来，但当前后台翻译还没有完成到这里。可以等待任务继续运行，或点击上方按钮重新翻译。")
                    with st.container(height=reading_panel_height, border=True):
                        st.markdown(
                            f"""
                            <div class="review-box">
                              <div class="section-title">待翻译章节</div>
                              <p>章节：{escape_html(current_section.get("label") or "章节")}</p>
                              <p class="muted">导航会先展示论文真实结构，译文完成后这里会自动变成可编辑阅读区。</p>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                else:
                    render_translation_editor(
                        current_section["translation"],
                        paper_id,
                        font_size,
                        line_height,
                        font_family,
                        text_color,
                        highlight_color,
                        editor_height=reading_panel_height,
                        storage_suffix=f"{current_section['key']}_{translation_version(current_section['translation'])}",
                    )
                with st.expander("复制全部章节纯文本译文"):
                    full_translation_text = str(cached.get("translation_text") or "").strip()
                    if not full_translation_text:
                        full_translation_text = "\n\n".join(
                            f"## {section['label']}\n\n{section['translation']}"
                            for section in translation_sections
                            if not section.get("pending") and section.get("translation")
                        )
                    st.text_area("全文中文翻译", full_translation_text, height=320, label_visibility="collapsed")
            else:
                st.info("暂无全文翻译。点击按钮后会在后台生成。")
            render_paper_chat_panel(paper_id, paper, summary, matrix, cached)

        with right_figures:
            st.markdown('<div class="section-title">原文组图</div>', unsafe_allow_html=True)
            figure_job = paper_action_job_id("figures", paper_id)
            figure_status = paper_action_task_panel(figure_job, "组图识别任务")
            figure_active = figure_status.get("status") in {"running", "cancelling"}
            fig_btn_col1, fig_btn_col2 = st.columns([1, 1])
            with fig_btn_col1:
                if st.button("后台重新识别组图", key=f"reextract_figures_{paper_id}", disabled=figure_active):
                    start_background_figure_reextract(paper_id, enable_llm=enable_llm)
                    st.success("已启动后台组图识别，可以切换页面。")
                    refresh()
            with fig_btn_col2:
                st.caption("只重跑图注/组图截图，不会重新翻译全文。")
            with st.container(height=figures_panel_height, border=True):
                if figures:
                    display_figures(
                        figures,
                        key_prefix=f"translation_figures_{paper_id}",
                        columns_per_row=1,
                        default_width=1500,
                        max_width=3000,
                    )
                else:
                    st.info("暂无原文组图。可重新处理本文献以提取组图。")

            with st.container(border=True):
                st.markdown('<div class="section-title">阅读笔记 / 综述素材</div>', unsafe_allow_html=True)
                note_path = get_settings().texts_dir / f"{paper_id}_reading_notes.md"
                note_text = note_path.read_text(encoding="utf-8") if note_path.exists() else ""
                notes = st.text_area(
                    "边看边写",
                    value=note_text,
                    height=notes_height,
                    key=f"translation_notes_{paper_id}",
                    label_visibility="collapsed",
                    placeholder="可以记录：本文核心机制、可借鉴实验设计、综述可用句子、待追问问题……",
                )
                note_col1, note_col2 = st.columns([1, 2])
                with note_col1:
                    if st.button("保存笔记", key=f"save_translation_notes_{paper_id}"):
                        note_path.write_text(notes, encoding="utf-8")
                        st.success("阅读笔记已保存")
                with note_col2:
                    st.caption("笔记保存在本文献对应的本地 Markdown 文件中。")

    elif detail_view == "矩阵字段":
        if not matrix:
            st.info("暂无矩阵记录。")
            matrix_status = matrix_task_panel()
            matrix_task_active = matrix_status.get("status") in {"running", "cancelling"}
            if st.button("后台为本文献生成矩阵行", disabled=matrix_task_active):
                start_background_matrix_fill([paper_id], enable_llm=False)
                st.success("已启动后台矩阵行生成，可以切换页面。")
                refresh()
        else:
            principle = st.text_area("原理", value=matrix.get("principle") or "", height=120)
            borrowable_insights = st.text_area("值得借鉴", value=matrix.get("borrowable_insights") or "", height=120)
            notes = st.text_area("notes", value=matrix.get("notes") or "", height=120)
            tags = st.text_input("tags", value=matrix.get("tags") or "")
            priority_options = ["", "低", "中", "高"]
            current_priority = matrix.get("reading_priority") or ""
            reading_priority = st.selectbox(
                "reading_priority",
                priority_options,
                index=priority_options.index(current_priority) if current_priority in priority_options else 0,
            )
            relevance_score = st.number_input(
                "relevance_score",
                min_value=0.0,
                max_value=100.0,
                value=float(matrix.get("relevance_score") or 0),
                step=1.0,
            )
            if st.button("保存矩阵编辑"):
                update_editable_fields(
                    paper_id,
                    notes,
                    tags,
                    reading_priority,
                    relevance_score,
                    principle,
                    borrowable_insights,
                )
                st.success("已保存")
                refresh()
            render_matrix_card(matrix, 0)

    elif detail_view == "处理日志":
        logs = load_logs(paper_id)
        if not logs.empty:
            st.dataframe(logs, use_container_width=True, hide_index=True)
        else:
            st.info("暂无日志。")


def _matrix_lookup_from_df(df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    if df.empty or "paper_id" not in df.columns:
        return {}
    return {str(row["paper_id"]): row.to_dict() for _, row in df.iterrows()}


def _paper_option_label(paper: dict[str, Any], matrix: dict[str, Any] | None = None) -> str:
    matrix = matrix or {}
    title_cn = str(matrix.get("title_cn") or paper.get("title_cn") or "").strip()
    title = str(paper.get("title") or paper.get("paper_id") or "Untitled").strip()
    display_title = title_cn or title
    return (
        f"{paper.get('group_name') or DEFAULT_GROUP} | "
        f"{paper.get('year') or 'Unknown'} | "
        f"{paper.get('first_author') or 'Unknown'} | "
        f"{display_title}"
    )


def _paper_search_blob(paper: dict[str, Any], matrix: dict[str, Any] | None = None) -> str:
    matrix = matrix or {}
    fields = [
        paper.get("paper_id"),
        paper.get("title"),
        paper.get("title_cn"),
        paper.get("authors"),
        paper.get("first_author"),
        paper.get("year"),
        paper.get("journal"),
        paper.get("abstract"),
        paper.get("keywords"),
        paper.get("group_name"),
        paper.get("summary_json"),
        matrix.get("title_cn"),
        matrix.get("research_field"),
        matrix.get("research_question"),
        matrix.get("principle"),
        matrix.get("method_type"),
        matrix.get("key_methods"),
        matrix.get("main_findings"),
        matrix.get("innovation"),
        matrix.get("borrowable_insights"),
        matrix.get("keywords_cn"),
        matrix.get("tags"),
        matrix.get("notes"),
    ]
    return "\n".join(str(item or "") for item in fields).casefold()


def build_library_ai_context(paper_ids: list[str]) -> str:
    papers_context: list[dict[str, Any]] = []
    for paper_id in paper_ids:
        paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
        if not paper:
            continue
        summary_row = fetch_one("SELECT summary_json, raw_response FROM summaries WHERE paper_id = ?", (paper_id,)) or {}
        summary = parse_summary_json_value(summary_row.get("summary_json"))
        if not summary and summary_row.get("raw_response"):
            summary = parse_summary_json_value(summary_row.get("raw_response"))
        matrix = fetch_one("SELECT * FROM matrix WHERE paper_id = ?", (paper_id,)) or {}
        section_row = fetch_one("SELECT * FROM sections WHERE paper_id = ?", (paper_id,)) or {}
        full_text = read_text_file(section_row.get("full_text_path"), max_chars=12000)
        figure_rows = fetch_all(
            """
            SELECT figure_label, page_number, caption, llm_interpretation
            FROM figures
            WHERE paper_id = ?
            ORDER BY page_number ASC
            LIMIT 10
            """,
            (paper_id,),
        )
        papers_context.append(
            {
                "paper_id": paper_id,
                "title": paper.get("title"),
                "title_cn": matrix.get("title_cn") or summary.get("title_cn"),
                "authors": paper.get("authors"),
                "first_author": paper.get("first_author"),
                "year": paper.get("year"),
                "journal": paper.get("journal"),
                "doi": paper.get("doi"),
                "group_name": paper.get("group_name") or DEFAULT_GROUP,
                "abstract": compact_text(str(paper.get("abstract") or section_row.get("abstract") or ""), 2600),
                "summary": {
                    "one_sentence_summary": summary.get("one_sentence_summary"),
                    "background": summary.get("background"),
                    "research_question": summary.get("research_question"),
                    "hypothesis": summary.get("hypothesis"),
                    "methods": summary.get("methods"),
                    "main_results": summary.get("main_results"),
                    "conclusion": summary.get("conclusion"),
                    "innovation": summary.get("innovation"),
                    "limitations": summary.get("limitations"),
                    "take_home_message": summary.get("take_home_message"),
                },
                "matrix": {
                    "research_field": matrix.get("research_field"),
                    "research_question": matrix.get("research_question"),
                    "principle": matrix.get("principle"),
                    "method_type": matrix.get("method_type"),
                    "sample_type": matrix.get("sample_type"),
                    "data_type": matrix.get("data_type"),
                    "model_system": matrix.get("model_system"),
                    "key_methods": matrix.get("key_methods"),
                    "main_findings": matrix.get("main_findings"),
                    "innovation": matrix.get("innovation"),
                    "borrowable_insights": matrix.get("borrowable_insights"),
                    "limitations": matrix.get("limitations"),
                    "future_directions": matrix.get("future_directions"),
                    "keywords_cn": matrix.get("keywords_cn"),
                    "notes": matrix.get("notes"),
                    "tags": matrix.get("tags"),
                },
                "sections": {
                    "introduction": compact_text(str(section_row.get("introduction") or ""), 2200),
                    "methods": compact_text(str(section_row.get("methods") or ""), 2200),
                    "results": compact_text(str(section_row.get("results") or ""), 2600),
                    "discussion": compact_text(str(section_row.get("discussion") or ""), 2200),
                    "conclusion": compact_text(str(section_row.get("conclusion") or ""), 1600),
                },
                "full_text_excerpt": compact_text(full_text, 6500),
                "figures": [
                    {
                        "figure_label": row.get("figure_label"),
                        "page_number": row.get("page_number"),
                        "caption": row.get("caption"),
                        "interpretation": read_json_or_raw(row.get("llm_interpretation") or "") if row.get("llm_interpretation") else "",
                    }
                    for row in figure_rows
                ],
            }
        )
    return compact_text(json.dumps({"selected_papers": papers_context}, ensure_ascii=False), 65000)


def ask_library_ai(question: str, paper_ids: list[str], history: list[dict[str, Any]]) -> dict[str, Any]:
    context = build_library_ai_context(paper_ids)
    recent_history = [
        {"role": item.get("role"), "content": item.get("content")}
        for item in history[-8:]
        if item.get("content")
    ]
    prompt = f"""
你是“小鸡毛文献库”的全库 AI 助手。请只基于用户选中的文献材料回答中文问题。

要求：
1. 只依据“文献库材料”作答，不要使用材料外知识补全结论。
2. 如果证据不足，明确写“根据当前已提取内容无法判断”，并说明缺少哪类材料。
3. 回答可以综合多篇论文，但每个关键判断都要说明来自哪篇文献。
4. 如果用户问“原理”，优先解释研究机制、方法学逻辑、因果链条、图和结论之间的关系。
5. 如果用户问“值得借鉴”，请从实验设计、变量控制、表征方法、图表组织、写作逻辑、可复用思路中提取，但不要泛泛发挥。
6. 输出必须是合法 JSON，不要输出 Markdown 代码块。

输出 JSON：
{{
  "answer": "中文回答",
  "evidence": [
    {{"paper_id": "", "title": "", "support": "这篇文献支持了什么判断"}}
  ],
  "related_papers": [
    {{"paper_id": "", "title": "", "why_relevant": "为什么相关"}}
  ],
  "uncertainty": "不确定或材料不足之处",
  "suggested_next_reading": ["建议继续阅读的文献或章节"]
}}

文献库材料：
{context}

最近对话：
{json.dumps(recent_history, ensure_ascii=False)}

用户问题：
{question}
""".strip()
    result = LLMClient().complete_json(prompt, temperature=0.2)
    data = result.parsed_json or {}
    if not data:
        data = {"answer": result.raw_response or "没有得到有效回答。", "evidence": [], "uncertainty": ""}
    return data


def _run_library_ai_job(chat_id: str, question: str, paper_ids: list[str]) -> None:
    job_id = ai_job_id("library", chat_id)
    try:
        start_task(job_id, total=1, label="全库 AI 助手")
        write_task_status(job_id, progress=0.1, step="load", message="正在读取已选文献")
        chat = load_ai_chat(chat_id)
        history = chat.get("messages", []) if chat else []
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止生成", progress=0.15)
            return
        write_task_status(job_id, progress=0.34, step="context", message="正在整理摘要、矩阵、正文和图注")
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止生成", progress=0.34)
            return
        write_task_status(job_id, progress=0.68, step="llm", message="正在调用 AI 生成回答")
        data = ask_library_ai(question, paper_ids, history)
        if is_cancel_requested(job_id):
            finish_task(job_id, status="cancelled", message="已停止，未写入本次回答", progress=0.85)
            return
        write_task_status(job_id, progress=0.92, step="save", message="正在保存回答")
        answer = str(data.get("answer") or data.get("raw_response") or "没有得到有效回答。")
        chat = load_ai_chat(chat_id)
        if chat:
            chat["paper_ids"] = paper_ids
            save_ai_chat(chat)
        append_ai_message(chat_id, "assistant", answer, data)
        finish_task(job_id, status="done", message="回答已完成", progress=1)
    except Exception as exc:
        finish_task(job_id, status="failed", message=str(exc), progress=float(read_task_status(job_id).get("progress") or 0))


def start_background_library_ai(chat_id: str, question: str, paper_ids: list[str]) -> None:
    job_id = ai_job_id("library", chat_id)
    clear_task(job_id)
    thread = threading.Thread(target=_run_library_ai_job, args=(chat_id, question, paper_ids), daemon=True)
    thread.start()


def render_library_ai_history(history: list[dict[str, Any]]) -> None:
    render_ai_messages(
        history,
        height=420,
        empty_text="还没有对话。可以问：某篇论文的核心原理是什么？这些文献有哪些共同机制？哪些实验设计值得借鉴？",
    )


def page_ai_assistant() -> None:
    st.header("AI 助手")
    papers = load_papers()
    if papers.empty:
        st.info("还没有文献。请先导入 PDF。")
        return

    matrix_df = load_matrix_df()
    matrix_lookup = _matrix_lookup_from_df(matrix_df)
    if "group_name" not in papers.columns:
        papers["group_name"] = DEFAULT_GROUP
    papers["group_name"] = papers["group_name"].fillna("").map(normalize_group_name)

    st.markdown(
        """
        <div class="review-box">
          <div class="section-title">基于文献库提问</div>
          <p class="muted">先圈定分组或关键词，再选择文献。AI 会基于摘要、矩阵字段、章节摘录和图注回答，不会主动编造库外信息。</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    chat_key = "library_ai_active_chat_id"
    library_chats = list_ai_chats(scope="library")
    if not library_chats:
        chat = create_ai_chat("library", title="新对话")
        library_chats = [chat]
        st.session_state[chat_key] = chat["chat_id"]

    active_chat_id = st.session_state.get(chat_key)
    if active_chat_id not in {chat.get("chat_id") for chat in library_chats}:
        active_chat_id = library_chats[0]["chat_id"]
        st.session_state[chat_key] = active_chat_id

    chat_col1, chat_col2, chat_col3 = st.columns([1, 3, 1])
    with chat_col1:
        if st.button("新建对话", type="primary"):
            chat = create_ai_chat("library", title="新对话")
            st.session_state[chat_key] = chat["chat_id"]
            refresh()
    chat_labels = {
        f"{chat.get('title') or '未命名对话'} | {chat.get('updated_at') or ''}": chat["chat_id"]
        for chat in library_chats
    }
    with chat_col2:
        selected_chat_label = st.selectbox(
            "历史对话",
            list(chat_labels.keys()),
            index=list(chat_labels.values()).index(active_chat_id) if active_chat_id in chat_labels.values() else 0,
        )
        active_chat_id = chat_labels[selected_chat_label]
        st.session_state[chat_key] = active_chat_id
    with chat_col3:
        if st.button("删除对话", disabled=len(library_chats) <= 1):
            delete_ai_chat(active_chat_id)
            remaining = list_ai_chats(scope="library")
            st.session_state[chat_key] = remaining[0]["chat_id"] if remaining else create_ai_chat("library", "新对话")["chat_id"]
            refresh()

    active_chat = load_ai_chat(active_chat_id)
    rename_col1, rename_col2 = st.columns([3, 1])
    with rename_col1:
        renamed_title = st.text_input(
            "当前对话名称",
            value=str(active_chat.get("title") or "新对话"),
            key=f"library_chat_rename_{active_chat_id}",
        )
    with rename_col2:
        st.write("")
        if st.button("保存名称", key=f"save_library_chat_name_{active_chat_id}"):
            if rename_ai_chat(active_chat_id, renamed_title):
                st.success("对话名称已更新")
                refresh()
            else:
                st.error("未找到这条对话，无法改名")

    col_group, col_keyword, col_limit = st.columns([1.2, 1.6, 0.8])
    with col_group:
        selected_groups = st.multiselect("分组筛选", list_groups(), default=[])
    with col_keyword:
        keyword = st.text_input("关键词筛选", placeholder="论文标题、中文标题、原理、方法、标签...")
    with col_limit:
        max_default = st.number_input("默认选中篇数", min_value=1, max_value=20, value=6, step=1)

    candidate_df = papers.copy()
    if selected_groups:
        candidate_df = candidate_df[candidate_df["group_name"].isin(selected_groups)]
    if keyword.strip():
        kw = keyword.strip().casefold()
        mask = []
        for _, row in candidate_df.iterrows():
            paper_id = str(row.get("paper_id") or "")
            mask.append(kw in _paper_search_blob(row.to_dict(), matrix_lookup.get(paper_id)).casefold())
        candidate_df = candidate_df[pd.Series(mask, index=candidate_df.index)]

    if candidate_df.empty:
        st.warning("当前筛选条件下没有文献。")
        return

    options = {
        _paper_option_label(row.to_dict(), matrix_lookup.get(str(row.get("paper_id")))): str(row.get("paper_id"))
        for _, row in candidate_df.iterrows()
    }
    labels = list(options.keys())
    saved_paper_ids = {str(pid) for pid in active_chat.get("paper_ids", []) if pid}
    default_labels = [label for label, pid in options.items() if pid in saved_paper_ids]
    if not default_labels:
        default_labels = labels[: min(int(max_default), len(labels))]
    selected_labels = st.multiselect(
        "选择参与回答的文献",
        labels,
        default=default_labels,
    )
    paper_ids = [options[label] for label in selected_labels]

    preview_rows = []
    for paper_id in paper_ids:
        paper_row = candidate_df[candidate_df["paper_id"].astype(str) == paper_id]
        if paper_row.empty:
            continue
        paper = paper_row.iloc[0].to_dict()
        matrix = matrix_lookup.get(paper_id, {})
        preview_rows.append(
            {
                "paper_id": paper_id,
                "分组": paper.get("group_name") or DEFAULT_GROUP,
                "中文标题": matrix.get("title_cn") or paper.get("title_cn") or "",
                "标题": paper.get("title") or "",
                "年份": paper.get("year") or "",
                "第一作者": paper.get("first_author") or "",
                "原理": matrix.get("principle") or "",
                "值得借鉴": matrix.get("borrowable_insights") or "",
            }
        )
    with st.expander("本次参与回答的文献", expanded=True):
        st.dataframe(pd.DataFrame(preview_rows), use_container_width=True, hide_index=True, height=260)

    active_chat = load_ai_chat(active_chat_id)
    history = active_chat.get("messages", []) if active_chat else []
    job_id = ai_job_id("library", active_chat_id)
    task_status = ai_task_panel(job_id, "AI 助手任务")
    is_running = task_status.get("status") in {"running", "cancelling"}
    render_library_ai_history(history)

    with st.form(f"library_ai_question_form_{active_chat_id}", clear_on_submit=True):
        question = st.text_area(
            "向 AI 助手提问",
            placeholder="例如：这些文献中关于 Zn(002) 晶面的核心原理是什么？哪几篇的实验设计最值得借鉴？",
            height=110,
        )
        submitted = st.form_submit_button("后台提问", type="primary", disabled=not paper_ids or is_running)

    if submitted:
        if not question.strip():
            st.warning("请先输入问题。")
        elif not get_settings().openai_api_key:
            st.error("未配置 OPENAI_API_KEY，无法调用 AI 助手。请到“设置”页面填写 API Key。")
        else:
            active_chat = load_ai_chat(active_chat_id)
            if active_chat:
                active_chat["paper_ids"] = paper_ids
                save_ai_chat(active_chat)
            append_ai_message(active_chat_id, "user", question.strip())
            start_background_library_ai(active_chat_id, question.strip(), paper_ids)
            st.success("已启动后台回答，可以切换页面。")
            refresh()


def page_review_writer() -> None:
    st.header("综述编写")
    papers = load_papers()
    if papers.empty:
        st.info("还没有可用于写综述的文献。请先导入 PDF。")
        return

    if "group_name" not in papers.columns:
        papers["group_name"] = DEFAULT_GROUP
    papers["group_name"] = papers["group_name"].fillna("").map(normalize_group_name)

    st.markdown(
        """
        <div class="review-box">
          <div class="section-title">选择材料</div>
          <p class="muted">先按分组圈定文献，再勾选具体论文。综述会基于中文解读、文献矩阵和正文摘录生成。</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_a, col_b = st.columns([1, 1])
    with col_a:
        selected_groups = st.multiselect("选择文献分组", list_groups(), default=[])
    with col_b:
        review_type = st.selectbox("综述类型", ["小综述", "系统性叙述综述", "研究进展", "立项背景", "讨论部分草稿"])

    candidate_df = papers[papers["group_name"].isin(selected_groups)] if selected_groups else papers
    options = {
        f"{row.get('group_name')} | {row.get('year') or 'Unknown'} | {row.get('first_author') or 'Unknown'} | {row.get('title') or row.get('paper_id')}": row["paper_id"]
        for _, row in candidate_df.iterrows()
    }
    selected_labels = st.multiselect("选择用于综述的文献", list(options.keys()), default=list(options.keys())[: min(8, len(options))])
    paper_ids = [options[label] for label in selected_labels]

    topic = st.text_input("综述主题", placeholder="例如：肿瘤微环境中单细胞测序研究进展")
    extra_instruction = st.text_area(
        "额外写作要求",
        placeholder="例如：重点比较方法学差异；最后写未来方向；适合开题报告背景部分。",
        height=120,
    )

    preview_cols = ["paper_id", "group_name", "title", "first_author", "year", "journal"]
    st.markdown('<div class="section-title">已选文献预览</div>', unsafe_allow_html=True)
    st.dataframe(
        candidate_df[candidate_df["paper_id"].isin(paper_ids)][[c for c in preview_cols if c in candidate_df.columns]],
        use_container_width=True,
        hide_index=True,
        height=260,
    )

    workflow_id = review_workflow_id(paper_ids, topic, review_type)
    workflow_key = f"{workflow_id}:{'_'.join(paper_ids)}:{topic}:{review_type}"
    review_state = st.session_state.setdefault("review_workflow", {})
    if review_state.get("workflow_id") != workflow_id:
        review_state.clear()
        review_state.update(load_review_workflow_state(workflow_id))
        review_state["workflow_id"] = workflow_id
        review_state["workflow_key"] = workflow_key
        review_state["topic"] = topic
        review_state["review_type"] = review_type
        review_state["paper_ids"] = paper_ids

    status = review_task_panel()
    status_workflow_id = status.get("workflow_id")
    can_attach_status_result = status_workflow_id == workflow_id or not status_workflow_id
    if status.get("status") == "done" and status.get("result") and can_attach_status_result:
        result_step = status.get("review_step")
        if result_step == "evidence":
            review_state["evidence"] = status["result"]
        elif result_step == "outline":
            review_state["outline"] = status["result"]
        elif result_step == "draft":
            review_state["draft"] = status["result"]
        elif result_step == "audit":
            review_state["audit"] = status["result"]
        review_state["topic"] = topic
        review_state["review_type"] = review_type
        review_state["paper_ids"] = paper_ids
        save_review_workflow_state(workflow_id, review_state)
    review_running = status.get("status") in {"running", "cancelling"}

    st.markdown('<div class="section-title">分步生成</div>', unsafe_allow_html=True)
    step_tabs = st.tabs(["1 证据整理", "2 生成大纲", "3 撰写草稿", "4 Nature 风格检查"])
    with step_tabs[0]:
        if st.button("后台生成证据表", type="primary", disabled=not paper_ids or review_running):
            start_background_review_job("evidence", workflow_id, topic, review_type, paper_ids, extra_instruction)
            st.success("证据整理已在后台启动，可以切换页面。")
            refresh()
        render_evidence_result(review_state.get("evidence"))

    with step_tabs[1]:
        if st.button("后台生成大纲", type="primary", disabled=not paper_ids or review_running):
            start_background_review_job(
                "outline",
                workflow_id,
                topic,
                review_type,
                paper_ids,
                extra_instruction,
                evidence=review_state.get("evidence"),
            )
            st.success("大纲生成已在后台启动，可以切换页面。")
            refresh()
        render_outline_result(review_state.get("outline"))
        if review_state.get("outline"):
            with st.expander("编辑大纲并重新识别对应文献", expanded=True):
                edited_outline_payload = editable_outline_from_widgets(review_state["outline"], workflow_id)
                edit_col1, edit_col2 = st.columns([1, 1])
                with edit_col1:
                    if st.button("保存修改后的大纲", key=f"save_outline_edit_{workflow_id}"):
                        review_state["outline"] = edited_outline_payload
                        save_review_workflow_state(workflow_id, review_state)
                        st.success("已保存修改后的大纲。")
                        refresh()
                with edit_col2:
                    if st.button("根据当前大纲重新识别对应文献", disabled=review_running, key=f"relink_outline_{workflow_id}"):
                        review_state["outline"] = edited_outline_payload
                        save_review_workflow_state(workflow_id, review_state)
                        start_background_review_job(
                            "outline_relink",
                            workflow_id,
                            topic,
                            review_type,
                            paper_ids,
                            extra_instruction,
                            evidence=review_state.get("evidence"),
                            outline=edited_outline_payload,
                        )
                        st.success("已启动大纲文献重识别，可以切换页面等待完成。")
                        refresh()

    with step_tabs[2]:
        if st.button("后台撰写综述草稿", type="primary", disabled=not paper_ids or review_running):
            start_background_review_job(
                "draft",
                workflow_id,
                topic,
                review_type,
                paper_ids,
                extra_instruction,
                evidence=review_state.get("evidence"),
                outline=review_state.get("outline"),
            )
            st.success("综述草稿已在后台启动，可以切换页面。")
            refresh()
        render_draft_result(review_state.get("draft"))

    with step_tabs[3]:
        current_draft = review_state.get("draft", {}).get("review_markdown", "")
        manual_draft = st.text_area("待检查综述草稿", value=current_draft, height=260)
        if st.button("后台 Nature 风格检查", type="primary", disabled=not manual_draft.strip() or review_running):
            start_background_review_job(
                "audit",
                workflow_id,
                topic,
                review_type,
                paper_ids,
                extra_instruction,
                outline=review_state.get("outline"),
                draft_text=manual_draft,
            )
            st.success("Nature 风格检查已在后台启动，可以切换页面。")
            refresh()
        render_audit_result(review_state.get("audit"))

    review_files = sorted(review_dir().glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    if review_files:
        with st.expander("历史综述草稿"):
            st.dataframe(
                pd.DataFrame({"文件": [path.name for path in review_files], "路径": [str(path) for path in review_files]}),
                use_container_width=True,
                hide_index=True,
            )


def wrap_text(value: Any, width: int = 42) -> str:
    text = str(value or "")
    if len(text) <= width:
        return text
    chunks = []
    current = ""
    for token in text.replace("；", "; ").replace("。", ". ").split(" "):
        if len(current) + len(token) + 1 > width and current:
            chunks.append(current.strip())
            current = token
        else:
            current += " " + token
    if current.strip():
        chunks.append(current.strip())
    return "\n".join(chunks) if chunks else text


def render_matrix_card(row: dict[str, Any], index: int) -> None:
    fields = [
        ("研究问题", "research_question", 0),
        ("原理", "principle", 0),
        ("方法类型", "method_type", 1),
        ("样本/体系", "sample_type", 1),
        ("数据类型", "data_type", 2),
        ("模型系统", "model_system", 2),
        ("关键方法", "key_methods", 1),
        ("主要发现", "main_findings", 2),
        ("创新点", "innovation", 3),
        ("值得借鉴", "borrowable_insights", 3),
        ("局限性", "limitations", 3),
        ("未来方向", "future_directions", 0),
        ("关键词", "keywords_cn", 1),
        ("标签", "tags", 2),
        ("备注", "notes", 3),
    ]
    field_html = "\n".join(
        f"""
        <div class="field-box g{group}">
          <div class="field-label">{label}</div>
          <div class="field-value">{escape_html(row.get(key) or "")}</div>
        </div>
        """
        for label, key, group in fields
    )
    st.markdown(
        f"""
        <div class="matrix-card c{index % 5}">
          <div class="paper-title">{escape_html(row.get("title") or "Untitled")}</div>
          <div class="muted">{escape_html(row.get("year") or "Unknown")} | {escape_html(row.get("first_author") or "Unknown")} | {escape_html(row.get("journal") or "")}</div>
          <div class="matrix-grid">{field_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


MATRIX_FILL_FIELDS = [
    "title_cn",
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
    "tags",
]


def matrix_blank_stats(df: pd.DataFrame) -> tuple[int, int]:
    if df.empty:
        return 0, 0
    blank_cells = 0
    affected_rows: set[Any] = set()
    for idx, row in df.iterrows():
        has_blank = False
        for col in MATRIX_FILL_FIELDS:
            if col not in row:
                continue
            value = row.get(col)
            try:
                is_blank = bool(pd.isna(value))
            except Exception:
                is_blank = False
            is_blank = is_blank or str(value or "").strip() == ""
            if col == "relevance_score":
                try:
                    is_blank = float(value or 0) == 0
                except Exception:
                    is_blank = True
            if is_blank:
                blank_cells += 1
                has_blank = True
        if has_blank:
            affected_rows.add(idx)
    return len(affected_rows), blank_cells


def matrix_job_id() -> str:
    return "matrix_generation"


def _run_matrix_job(mode: str, paper_ids: list[str], enable_llm: bool) -> None:
    job_id = matrix_job_id()
    if mode == "build":
        paper_ids = [str(row["paper_id"]) for row in fetch_all("SELECT paper_id FROM papers ORDER BY import_time DESC")]
        label = "文献矩阵生成/重建"
        step_name = "matrix_build"
    else:
        paper_ids = _unique_paper_ids(paper_ids)
        label = "文献矩阵空白补全"
        step_name = "matrix_fill"

    total = len(paper_ids)
    results: list[dict[str, str]] = []
    success = 0
    try:
        start_task(job_id, total=total, label=label)
        write_task_status(job_id, mode=mode, enable_llm=enable_llm)
        if total == 0:
            finish_task(job_id, status="done", message="没有可处理的文献")
            return
        if enable_llm and not get_settings().openai_api_key:
            finish_task(job_id, status="failed", message="未配置 OPENAI_API_KEY，无法使用大模型生成矩阵字段")
            return

        for index, paper_id in enumerate(paper_ids, start=1):
            if is_cancel_requested(job_id):
                write_task_status(job_id, results=results)
                finish_task(job_id, status="cancelled", message=f"已取消：已处理 {index - 1}/{total}")
                return

            paper = fetch_one("SELECT title, first_author, year FROM papers WHERE paper_id = ?", (paper_id,)) or {}
            title = str(paper.get("title") or paper_id)
            write_task_status(
                job_id,
                status="cancelling" if is_cancel_requested(job_id) else "running",
                current=index,
                total=total,
                progress=(index - 1) / max(total, 1),
                step=step_name,
                message=f"正在处理 {index}/{total}：{compact_text(title, 52)}",
                results=results,
            )
            try:
                if mode == "build":
                    row = build_matrix_for_paper(paper_id, enable_llm=enable_llm)
                    message = "已生成/重建"
                else:
                    row = fill_blank_matrix_for_paper(paper_id, enable_llm=enable_llm)
                    message = f"已补全 {int(row.get('_filled_fields') or 0)} 个字段"
                success += 1
                results.append(
                    {
                        "paper_id": paper_id,
                        "status": "success",
                        "title": str(row.get("title") or title),
                        "message": message,
                    }
                )
            except Exception as exc:
                log_step(paper_id, step_name, "error", str(exc))
                results.append(
                    {
                        "paper_id": paper_id,
                        "status": "failed",
                        "title": title,
                        "message": str(exc),
                    }
                )

            write_task_status(
                job_id,
                current=index,
                total=total,
                progress=index / max(total, 1),
                message=f"已处理 {index}/{total}",
                results=results,
            )

        finish_task(job_id, status="done", message=f"完成：成功 {success}/{total}")
    except Exception as exc:
        finish_task(job_id, status="failed", message=str(exc))


def start_background_matrix_build(enable_llm: bool) -> None:
    clear_task(matrix_job_id())
    thread = threading.Thread(target=_run_matrix_job, args=("build", [], enable_llm), daemon=True)
    thread.start()


def start_background_matrix_fill(paper_ids: list[str], enable_llm: bool) -> None:
    clear_task(matrix_job_id())
    thread = threading.Thread(target=_run_matrix_job, args=("fill", _unique_paper_ids(paper_ids), enable_llm), daemon=True)
    thread.start()


def matrix_task_panel() -> dict[str, Any]:
    job_id = matrix_job_id()
    status = read_task_status(job_id)
    if not status:
        return {}
    is_active = status.get("status") in {"running", "cancelling"}
    css_class = "status-running" if is_active else "status-done"
    progress = float(status.get("progress") or 0)
    st.markdown(
        f"""
        <div class="{css_class}">
          <strong>文献矩阵任务：</strong>{escape_html(status.get("label") or "")}
          <span class="muted"> | {escape_html(status.get("message") or "")}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(min(max(progress, 0), 1))
    cols = st.columns([1, 1, 1, 4])
    with cols[0]:
        st.caption(f"{int(progress * 100)}%")
    with cols[1]:
        if is_active and st.button("刷新矩阵进度", key="refresh_matrix_job"):
            refresh()
        elif not is_active and st.button("清除矩阵任务", key="clear_matrix_job"):
            clear_task(job_id)
            st.cache_data.clear()
            refresh()
    with cols[2]:
        if is_active:
            disabled = bool(status.get("cancel_requested"))
            if st.button("停止矩阵任务", disabled=disabled, key="cancel_matrix_job"):
                request_cancel_task(job_id)
                refresh()
    failures = [item for item in status.get("results", []) if item.get("status") == "failed"]
    if failures:
        with st.expander("查看矩阵任务失败项"):
            st.dataframe(pd.DataFrame(failures), use_container_width=True, hide_index=True)
    return status


def page_matrix() -> None:
    st.header("文献矩阵")
    matrix_status = matrix_task_panel()
    matrix_task_active = matrix_status.get("status") in {"running", "cancelling"}
    col_a, col_b = st.columns([1, 3])
    with col_a:
        matrix_llm = st.toggle("重建时使用大模型补全字段", value=False)
        if st.button(
            "后台生成/重建矩阵",
            type="primary",
            disabled=matrix_task_active or (matrix_llm and not get_settings().openai_api_key),
        ):
            start_background_matrix_build(enable_llm=matrix_llm)
            st.success("文献矩阵生成已在后台启动，可以切换到其他页面。")
            refresh()
        if matrix_llm and not get_settings().openai_api_key:
            st.warning("未配置 OPENAI_API_KEY，无法使用大模型重建字段。")
    with col_b:
        view_mode = st.segmented_control("查看方式", ["卡片阅读", "表格编辑"], default="卡片阅读")

    df = load_matrix_df()
    if df.empty:
        if matrix_task_active:
            st.info("矩阵正在后台生成。可以切换页面，回来后点“刷新矩阵进度”查看。")
        else:
            st.info("暂无矩阵记录。点击上方“后台生成/重建矩阵”。")
        return

    if "group_name" not in df.columns:
        df["group_name"] = DEFAULT_GROUP
    df["group_name"] = df["group_name"].fillna("").map(normalize_group_name)

    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        group_filter = st.multiselect("分组", sorted([x for x in df["group_name"].dropna().unique() if x]))
    with col2:
        year = st.multiselect("年份", sorted([x for x in df["year"].dropna().unique() if x]))
    with col3:
        author = st.multiselect("第一作者", sorted([x for x in df["first_author"].dropna().unique() if x]))
    with col4:
        priority = st.multiselect("阅读优先级", sorted([x for x in df["reading_priority"].dropna().unique() if x]))
    with col5:
        keyword = st.text_input("关键词/标签")

    filtered = df.copy()
    if group_filter:
        filtered = filtered[filtered["group_name"].isin(group_filter)]
    if year:
        filtered = filtered[filtered["year"].isin(year)]
    if author:
        filtered = filtered[filtered["first_author"].isin(author)]
    if priority:
        filtered = filtered[filtered["reading_priority"].isin(priority)]
    if keyword:
        mask = pd.Series(False, index=filtered.index)
        for col in [
            "title",
            "title_cn",
            "keywords_cn",
            "tags",
            "method_type",
            "research_question",
            "principle",
            "borrowable_insights",
        ]:
            if col not in filtered.columns:
                continue
            mask = mask | filtered[col].fillna("").str.contains(keyword, case=False, regex=False)
        filtered = filtered[mask]

    blank_rows, blank_cells = matrix_blank_stats(filtered)
    fill_col1, fill_col2, fill_col3 = st.columns([1.6, 1.2, 3])
    with fill_col1:
        fill_with_llm = st.toggle("补全空白时调用大模型", value=bool(get_settings().openai_api_key))
    with fill_col2:
        if st.button(
            "后台补全当前筛选空白字段",
            disabled=filtered.empty or blank_cells == 0 or matrix_task_active or (fill_with_llm and not get_settings().openai_api_key),
            type="primary",
        ):
            start_background_matrix_fill(filtered["paper_id"].astype(str).tolist(), enable_llm=fill_with_llm)
            st.success(f"已启动后台补全：{blank_rows} 篇文献、{blank_cells} 个空白字段。")
            refresh()
    with fill_col3:
        if blank_cells:
            st.caption(f"当前筛选结果中有 {blank_rows} 篇文献存在空白矩阵字段，共 {blank_cells} 个空白。不会覆盖已填写内容和 notes。")
        else:
            st.caption("当前筛选结果没有需要补全的矩阵空白字段。")
        if fill_with_llm and not get_settings().openai_api_key:
            st.warning("未配置 OPENAI_API_KEY，无法使用大模型补全。")

    if view_mode == "卡片阅读":
        st.caption(f"共 {len(filtered)} 条记录")
        for idx, (_, row) in enumerate(filtered.iterrows()):
            render_matrix_card(row.to_dict(), idx)
    else:
        display_df = filtered.copy()
        for col in display_df.columns:
            if col not in ["paper_id", "year", "relevance_score"]:
                display_df[col] = display_df[col].map(lambda x: wrap_text(x, 48))
        render_column_order_controls("matrix_editor", list(display_df.columns), "文献矩阵表", fixed_first=["paper_id"])
        display_df = apply_column_order(display_df, "matrix_editor", fixed_first=["paper_id"])
        editable_cols = ["principle", "borrowable_insights", "notes", "tags", "reading_priority", "relevance_score"]
        edited = st.data_editor(
            display_df,
            use_container_width=True,
            hide_index=True,
            disabled=[col for col in display_df.columns if col not in editable_cols],
            num_rows="fixed",
            height=620,
            column_config={
                "title": st.column_config.TextColumn("title", width="large"),
                "title_cn": st.column_config.TextColumn("title_cn", width="large"),
                "research_question": st.column_config.TextColumn("research_question", width="large"),
                "principle": st.column_config.TextColumn("principle", width="large"),
                "main_findings": st.column_config.TextColumn("main_findings", width="large"),
                "borrowable_insights": st.column_config.TextColumn("borrowable_insights", width="large"),
                "notes": st.column_config.TextColumn("notes", width="medium"),
            },
        )
        if st.button("保存表格中的可编辑字段"):
            for _, row in edited.iterrows():
                update_editable_fields(
                    row["paper_id"],
                    str(row.get("notes") or ""),
                    str(row.get("tags") or ""),
                    str(row.get("reading_priority") or ""),
                    float(row.get("relevance_score") or 0),
                    str(row.get("principle") or ""),
                    str(row.get("borrowable_insights") or ""),
                )
            st.success("已保存编辑字段")
            refresh()

    csv_path, xlsx_path = export_matrix()
    st.download_button("下载 CSV", data=Path(csv_path).read_bytes(), file_name="literature_matrix.csv", mime="text/csv")
    st.download_button(
        "下载 Excel",
        data=Path(xlsx_path).read_bytes(),
        file_name="literature_matrix.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


ENV_KEYS = [
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_MODEL",
    "OPENAI_TIMEOUT_SECONDS",
    "LIBRARY_DIR",
    "INCOMING_DIR",
    "DATABASE_PATH",
]


def env_file_path() -> Path:
    return Path(__file__).with_name(".env")


def read_env_values() -> dict[str, str]:
    path = env_file_path()
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def write_env_values(updated: dict[str, str]) -> None:
    path = env_file_path()
    old_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    written: set[str] = set()
    new_lines: list[str] = []
    for line in old_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
        key, _value = stripped.split("=", 1)
        key = key.strip()
        if key in updated:
            new_lines.append(f"{key}={updated[key]}")
            written.add(key)
        else:
            new_lines.append(line)
    for key in ENV_KEYS:
        if key in updated and key not in written:
            new_lines.append(f"{key}={updated[key]}")
    path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")


def apply_runtime_settings(values: dict[str, str]) -> None:
    for key, value in values.items():
        os.environ[key] = value
    get_settings.cache_clear()
    st.cache_resource.clear()
    get_settings().ensure_dirs()
    init_db()


def page_settings() -> None:
    st.header("设置")
    settings = get_settings()
    env_values = read_env_values()

    with st.form("settings_form"):
        library_dir = st.text_input("文献库路径", value=env_values.get("LIBRARY_DIR", str(settings.library_dir)))
        incoming_dir = st.text_input("incoming 文件夹路径", value=env_values.get("INCOMING_DIR", str(settings.incoming_dir)))
        database_path = st.text_input("数据库路径", value=env_values.get("DATABASE_PATH", str(settings.database_path)))
        openai_base_url = st.text_input("OPENAI_BASE_URL", value=env_values.get("OPENAI_BASE_URL", settings.openai_base_url))
        openai_model = st.text_input("OPENAI_MODEL", value=env_values.get("OPENAI_MODEL", settings.openai_model))
        openai_timeout = st.number_input(
            "OPENAI_TIMEOUT_SECONDS",
            min_value=15,
            max_value=600,
            value=int(float(env_values.get("OPENAI_TIMEOUT_SECONDS", settings.openai_timeout_seconds) or 120)),
            step=15,
            help="单次 AI 请求最长等待秒数。超时后任务会失败或停止，不会无限卡住。",
        )
        openai_api_key = st.text_input("OPENAI_API_KEY", value=env_values.get("OPENAI_API_KEY", settings.openai_api_key), type="password")
        submitted = st.form_submit_button("保存设置", type="primary")

    if submitted:
        new_values = {
            "OPENAI_API_KEY": openai_api_key.strip(),
            "OPENAI_BASE_URL": openai_base_url.strip().rstrip("/"),
            "OPENAI_MODEL": openai_model.strip(),
            "OPENAI_TIMEOUT_SECONDS": str(int(openai_timeout)),
            "LIBRARY_DIR": library_dir.strip(),
            "INCOMING_DIR": incoming_dir.strip(),
            "DATABASE_PATH": database_path.strip(),
        }
        missing = [key for key in ["LIBRARY_DIR", "INCOMING_DIR", "DATABASE_PATH"] if not new_values[key]]
        if missing:
            st.error(f"这些配置不能为空：{', '.join(missing)}")
        else:
            write_env_values(new_values)
            apply_runtime_settings(new_values)
            st.success("已保存到 .env，并已创建对应目录。建议重启 Streamlit。")

    settings = get_settings()
    st.write("API Key 状态：", "已配置" if settings.openai_api_key else "未配置")
    st.caption("路径修改后，新导入的文献会使用新位置；旧文件不会自动搬迁。")
    if st.button("测试 API 配置"):
        if not settings.openai_api_key:
            st.error("OPENAI_API_KEY 未配置")
        else:
            from llm.client import LLMClient

            result = LLMClient().complete_json('Please output {"ok": true, "message": "pong"}')
            st.json(result.parsed_json or {"raw": result.raw_response})

    st.subheader("线条小狗元素")
    st.caption("上传你提供的线条小狗图片后，侧边栏和右下角会直接使用这些原图。支持 png/jpg/webp/gif。")
    dog_uploads = st.file_uploader(
        "上传小狗图片",
        type=["png", "jpg", "jpeg", "webp", "gif"],
        accept_multiple_files=True,
        key="dog_asset_uploads",
    )
    if dog_uploads and st.button("保存小狗图片"):
        saved = 0
        for index, uploaded in enumerate(dog_uploads, start=1):
            suffix = Path(uploaded.name).suffix.lower() or ".png"
            safe_name = re.sub(r"[^a-zA-Z0-9_.-]+", "_", Path(uploaded.name).stem).strip("._") or f"dog_{index}"
            target = dog_assets_dir() / f"{safe_name}{suffix}"
            counter = 1
            while target.exists():
                target = dog_assets_dir() / f"{safe_name}_{counter:03d}{suffix}"
                counter += 1
            target.write_bytes(uploaded.getbuffer())
            saved += 1
        st.success(f"已保存 {saved} 张小狗图片。刷新后会显示在页面中。")
        refresh()

    dog_files = dog_image_files()
    if dog_files:
        st.write(f"当前已有 {len(dog_files)} 张小狗图片：")
        order_df = pd.DataFrame(
            {
                "顺序": list(range(1, len(dog_files) + 1)),
                "文件名": [path.name for path in dog_files],
            }
        )
        edited_order = st.data_editor(
            order_df,
            use_container_width=True,
            hide_index=True,
            disabled=["文件名"],
            num_rows="fixed",
            key="dog_order_editor",
        )
        order_col1, order_col2 = st.columns([1, 3])
        with order_col1:
            if st.button("保存小狗顺序"):
                sorted_rows = edited_order.copy()
                sorted_rows["顺序"] = pd.to_numeric(sorted_rows["顺序"], errors="coerce").fillna(9999)
                sorted_rows = sorted_rows.sort_values(["顺序", "文件名"])
                save_dog_order(sorted_rows["文件名"].astype(str).tolist())
                st.success("已保存小狗图片顺序。")
                refresh()
        with order_col2:
            st.caption("排序后：第 1 张用于侧边栏，第 2 张用于右下角；只有 1 张时两处都使用它。")
        preview_cols = st.columns(min(4, len(dog_files)))
        for index, path in enumerate(dog_files[:8]):
            with preview_cols[index % len(preview_cols)]:
                st.image(str(path), caption=path.name, use_container_width=True)
    else:
        st.info(f"还没有小狗图片。也可以手动把图片放到：{dog_assets_dir()}")

    st.subheader("当前目录")
    st.code(os.getcwd())


def main() -> None:
    bootstrap()
    preserve_cross_page_state()
    render_dog_decor()
    page = sidebar_navigation()
    task_banner()
    if page == "导入文献":
        page_import()
    elif page == "文献库":
        page_library()
    elif page == "文献详情":
        page_detail()
    elif page == "AI 助手":
        page_ai_assistant()
    elif page == "综述编写":
        page_review_writer()
    elif page == "文献矩阵":
        page_matrix()
    elif page == "设置":
        page_settings()


if __name__ == "__main__":
    main()
