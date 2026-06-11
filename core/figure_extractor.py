from __future__ import annotations

import html
import json
import re
import shutil
import uuid
from pathlib import Path

import fitz

from config.settings import get_settings
from database.db import execute, fetch_all
from llm.client import LLMClient
from llm.prompts import figure_prompt
from models.schemas import FigureRecord
from utils.logging_utils import log_step
from utils.text_utils import compact_text


CAPTION_LINE_RE = re.compile(r"^\s*((?:Figure|Fig\.?|\u56fe)\s*\d+[A-Za-z]?)\s*[\.:：]?\s*(.*)", re.I)
NEXT_OBJECT_RE = re.compile(r"^\s*(?:Figure|Fig\.?|\u56fe|Table|Tab\.?|\u8868)\s*\d+", re.I)


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _caption_blocks_from_text(text: str) -> list[tuple[str, str]]:
    lines = [line.strip() for line in (text or "").splitlines()]
    captions: list[tuple[str, str]] = []
    index = 0
    while index < len(lines):
        match = CAPTION_LINE_RE.match(lines[index])
        if not match:
            index += 1
            continue
        label = _clean_text(match.group(1))
        parts = [_clean_text(match.group(2))]
        cursor = index + 1
        while cursor < len(lines) and len(" ".join(parts)) < 1400:
            line = lines[cursor].strip()
            if not line:
                cursor += 1
                continue
            if NEXT_OBJECT_RE.match(line):
                break
            parts.append(line)
            cursor += 1
        caption = _clean_text(" ".join(part for part in parts if part))
        captions.append((label, caption))
        index = cursor
    return captions


def extract_captions_by_page(pages: list[str]) -> dict[int, list[tuple[str, str]]]:
    return {index: _caption_blocks_from_text(text) for index, text in enumerate(pages, start=1)}


def clear_figures(paper_id: str) -> None:
    settings = get_settings()
    for row in fetch_all("SELECT image_path FROM figures WHERE paper_id = ?", (paper_id,)):
        image_path = row.get("image_path")
        if image_path:
            Path(image_path).unlink(missing_ok=True)
    execute("DELETE FROM figures WHERE paper_id = ?", (paper_id,))
    figure_dir = settings.figures_dir / paper_id
    if figure_dir.exists() and figure_dir.is_dir():
        shutil.rmtree(figure_dir, ignore_errors=True)
    (settings.figure_boards_dir / f"{paper_id}.html").unlink(missing_ok=True)


def _upsert_figure(record: FigureRecord) -> None:
    execute(
        """
        INSERT OR REPLACE INTO figures
        (figure_id, paper_id, figure_label, page_number, image_path, caption, llm_interpretation)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.figure_id,
            record.paper_id,
            record.figure_label,
            record.page_number,
            record.image_path,
            record.caption,
            record.llm_interpretation,
        ),
    )


def _caption_rects(page: fitz.Page) -> list[tuple[str, fitz.Rect]]:
    rects: list[tuple[str, fitz.Rect]] = []
    for block in page.get_text("blocks"):
        if len(block) < 5:
            continue
        text = str(block[4] or "")
        first_line = text.splitlines()[0] if text.splitlines() else text
        match = CAPTION_LINE_RE.match(first_line)
        if match:
            rects.append((_clean_text(match.group(1)), fitz.Rect(block[:4])))
    return sorted(rects, key=lambda item: (item[1].y0, item[1].x0))


def _clip_for_caption(page: fitz.Page, caption_rect: fitz.Rect, previous_caption_rect: fitz.Rect | None = None) -> fitz.Rect:
    page_rect = page.rect
    margin_x = 18
    top = page_rect.y0 + 18
    if previous_caption_rect is not None:
        top = min(caption_rect.y0 - 40, previous_caption_rect.y1 + 14)
    bottom = min(page_rect.y1 - 10, caption_rect.y1 + 30)
    if bottom - top < page_rect.height * 0.35:
        top = max(page_rect.y0 + 18, caption_rect.y0 - page_rect.height * 0.80)
    return fitz.Rect(page_rect.x0 + margin_x, top, page_rect.x1 - margin_x, bottom)


def _render_clip(page: fitz.Page, clip: fitz.Rect, output_path: Path) -> None:
    matrix = fitz.Matrix(6.0, 6.0)
    pix = page.get_pixmap(matrix=matrix, clip=clip, alpha=False)
    pix.save(output_path)


def _fallback_page_screenshot(page: fitz.Page, output_path: Path) -> None:
    page_rect = page.rect
    clip = fitz.Rect(page_rect.x0 + 18, page_rect.y0 + 28, page_rect.x1 - 18, page_rect.y1 - 28)
    _render_clip(page, clip, output_path)


def extract_figures(pdf_path: Path, paper_id: str, pages: list[str], enable_llm: bool = True) -> list[FigureRecord]:
    settings = get_settings()
    clear_figures(paper_id)
    output_dir = settings.figures_dir / paper_id
    output_dir.mkdir(parents=True, exist_ok=True)
    captions_by_page = extract_captions_by_page(pages)
    records: list[FigureRecord] = []
    llm = LLMClient() if enable_llm else None

    try:
        with fitz.open(pdf_path) as doc:
            for page_index in range(len(doc)):
                page = doc[page_index]
                page_number = page_index + 1
                captions = captions_by_page.get(page_number, [])
                if not captions:
                    continue
                caption_rects = _caption_rects(page)

                for fig_index, (label, caption) in enumerate(captions, start=1):
                    if page_number == 1 and not caption:
                        continue
                    figure_id = f"{paper_id}_fig_{page_number}_{fig_index}_{uuid.uuid4().hex[:8]}"
                    image_path = output_dir / f"{figure_id}.png"

                    rect = caption_rects[fig_index - 1][1] if fig_index - 1 < len(caption_rects) else None
                    previous_rect = caption_rects[fig_index - 2][1] if fig_index >= 2 and fig_index - 2 < len(caption_rects) else None
                    if rect is not None:
                        _render_clip(page, _clip_for_caption(page, rect, previous_rect), image_path)
                    else:
                        _fallback_page_screenshot(page, image_path)

                    interpretation = ""
                    if llm and caption:
                        prompt = figure_prompt(label, caption, compact_text(pages[page_index], 4000))
                        llm_result = llm.complete_json(prompt)
                        interpretation = json.dumps(
                            llm_result.parsed_json or {"raw_response": llm_result.raw_response},
                            ensure_ascii=False,
                        )

                    record = FigureRecord(
                        figure_id=figure_id,
                        paper_id=paper_id,
                        figure_label=label or f"Figure p{page_number}-{fig_index}",
                        page_number=page_number,
                        image_path=str(image_path),
                        caption=caption,
                        llm_interpretation=interpretation,
                    )
                    _upsert_figure(record)
                    records.append(record)
    except Exception as exc:
        log_step(paper_id, "figure_extract", "error", str(exc))

    return records


def build_figure_board(paper_id: str, title: str, figures: list[FigureRecord]) -> Path:
    settings = get_settings()
    board_path = settings.figure_boards_dir / f"{paper_id}.html"
    cards = []
    for fig in figures:
        interpretation = {}
        if fig.llm_interpretation:
            try:
                interpretation = json.loads(fig.llm_interpretation)
            except json.JSONDecodeError:
                interpretation = {"raw": fig.llm_interpretation}
        cards.append(
            f"""
            <section class="figure-card">
              <h2>{html.escape(fig.figure_label or "Figure")}</h2>
              <p class="page">Page {fig.page_number}</p>
              <img src="{html.escape(Path(fig.image_path).as_posix())}" alt="{html.escape(fig.figure_label)}">
              <h3>Original caption</h3>
              <p>{html.escape(fig.caption or "No caption detected.")}</p>
              <h3>Chinese caption</h3>
              <p>{html.escape(str(interpretation.get("caption_cn", "")))}</p>
              <h3>Interpretation</h3>
              <p>{html.escape(str(interpretation.get("what_it_shows", interpretation.get("raw", ""))))}</p>
              <p>{html.escape(str(interpretation.get("key_observation", "")))}</p>
              <p>{html.escape(str(interpretation.get("relation_to_paper", "")))}</p>
            </section>
            """
        )
    html_text = f"""
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>{html.escape(title or paper_id)} - Figure Board</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 28px; line-height: 1.6; color: #1f2933; }}
    h1 {{ font-size: 26px; }}
    .figure-card {{ border: 1px solid #d6dde5; border-radius: 8px; padding: 18px; margin: 20px 0; max-width: 980px; }}
    .page {{ color: #617080; }}
    img {{ max-width: 920px; width: 100%; height: auto; border: 1px solid #e3e8ef; }}
  </style>
</head>
<body>
  <h1>{html.escape(title or paper_id)}</h1>
  {''.join(cards) if cards else '<p>No figures extracted.</p>'}
</body>
</html>
"""
    board_path.write_text(html_text, encoding="utf-8")
    return board_path
