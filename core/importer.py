from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Callable

from config.settings import get_settings
from core.figure_extractor import build_figure_board, clear_figures, extract_figures
from core.metadata import extract_basic_metadata
from core.paper_groups import DEFAULT_GROUP, group_dir
from core.pdf_text import extract_pdf_text
from core.renamer import build_pdf_filename
from core.section_parser import parse_sections
from core.summarizer import save_summary, summarize_paper
from database.db import execute, fetch_all, fetch_one, init_db
from models.schemas import ImportResult, PaperMetadata, SectionBundle
from utils.logging_utils import log_step
from utils.text_utils import truncate_for_db


ProgressCallback = Callable[[str, str], None]


def _notify(callback: ProgressCallback | None, step: str, message: str) -> None:
    if callback:
        callback(step, message)


def _insert_or_replace_paper(metadata: PaperMetadata, error_message: str = "") -> None:
    execute(
        """
        INSERT INTO papers
        (paper_id, original_filename, stored_filename, stored_path, title, authors, first_author,
         year, journal, doi, abstract, keywords, group_name, import_time, processing_status, error_message)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(paper_id) DO UPDATE SET
          original_filename = excluded.original_filename,
          stored_filename = excluded.stored_filename,
          stored_path = excluded.stored_path,
          title = excluded.title,
          authors = excluded.authors,
          first_author = excluded.first_author,
          year = excluded.year,
          journal = excluded.journal,
          doi = excluded.doi,
          abstract = excluded.abstract,
          keywords = excluded.keywords,
          group_name = excluded.group_name,
          import_time = excluded.import_time,
          processing_status = excluded.processing_status,
          error_message = excluded.error_message,
          updated_at = CURRENT_TIMESTAMP
        """,
        (
            metadata.paper_id,
            metadata.original_filename,
            metadata.stored_filename,
            metadata.stored_path,
            metadata.title,
            metadata.authors_text(),
            metadata.first_author,
            metadata.year,
            metadata.journal,
            metadata.doi,
            metadata.abstract,
            metadata.keywords_text(),
            metadata.group_name or DEFAULT_GROUP,
            metadata.import_time,
            metadata.processing_status,
            error_message,
        ),
    )


def _update_status(paper_id: str, status: str, error_message: str = "") -> None:
    execute(
        "UPDATE papers SET processing_status = ?, error_message = ?, updated_at = CURRENT_TIMESTAMP WHERE paper_id = ?",
        (status, error_message, paper_id),
    )


def _save_sections(paper_id: str, bundle: SectionBundle) -> tuple[Path, Path]:
    settings = get_settings()
    text_path = settings.texts_dir / f"{paper_id}.txt"
    sections_path = settings.sections_dir / f"{paper_id}.json"
    text_path.write_text(bundle.full_text, encoding="utf-8")
    sections_path.write_text(json.dumps(bundle.to_storage_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    execute(
        """
        INSERT OR REPLACE INTO sections
        (paper_id, full_text_path, sections_json_path, abstract, introduction, methods, results,
         discussion, conclusion, references_text)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            paper_id,
            str(text_path),
            str(sections_path),
            truncate_for_db(bundle.abstract),
            truncate_for_db(bundle.introduction),
            truncate_for_db(bundle.methods),
            truncate_for_db(bundle.results),
            truncate_for_db(bundle.discussion),
            truncate_for_db(bundle.conclusion),
            truncate_for_db(bundle.references),
        ),
    )
    return text_path, sections_path


def _paper_metadata_from_row(paper: dict) -> PaperMetadata:
    return PaperMetadata(
        paper_id=paper["paper_id"],
        original_filename=paper["original_filename"] or "",
        stored_filename=paper["stored_filename"] or "",
        stored_path=paper["stored_path"] or "",
        title=paper["title"] or "",
        authors=[a.strip() for a in (paper["authors"] or "").split(";") if a.strip()],
        first_author=paper["first_author"] or "",
        year=paper["year"] or "",
        journal=paper["journal"] or "",
        doi=paper["doi"] or "",
        abstract=paper["abstract"] or "",
        keywords=[k.strip() for k in (paper["keywords"] or "").split(";") if k.strip()],
        group_name=paper.get("group_name") or DEFAULT_GROUP,
        import_time=paper["import_time"] or "",
        processing_status=paper["processing_status"] or "pending",
    )


def import_pdf(
    pdf_path: str | Path,
    process_now: bool = True,
    enable_llm: bool = True,
    group_name: str = DEFAULT_GROUP,
    progress_callback: ProgressCallback | None = None,
) -> ImportResult:
    init_db()
    settings = get_settings()
    source = Path(pdf_path)
    if not source.exists():
        raise FileNotFoundError(source)
    if source.suffix.lower() != ".pdf":
        raise ValueError(f"Only PDF files are supported: {source}")

    paper_id = uuid.uuid4().hex
    _notify(progress_callback, "start", f"Preparing {source.name}")
    log_step(paper_id, "import", "started", f"Importing {source}")

    _notify(progress_callback, "text", "Extracting first-page text")
    first_text_bundle = extract_pdf_text(str(source), paper_id=paper_id)
    first_page_text = first_text_bundle.pages[0] if first_text_bundle.pages else ""
    _notify(progress_callback, "metadata", "Extracting metadata")
    metadata = extract_basic_metadata(source, source.name, first_page_text, allow_llm=enable_llm)
    metadata.paper_id = paper_id
    metadata.group_name = group_name or DEFAULT_GROUP
    target_path = build_pdf_filename(metadata, source.name, group_dir(metadata.group_name))
    _notify(progress_callback, "copy", f"Copying to {target_path.name}")
    shutil.copy2(source, target_path)
    metadata.stored_filename = target_path.name
    metadata.stored_path = str(target_path)
    metadata.processing_status = "imported"
    _insert_or_replace_paper(metadata)
    log_step(paper_id, "import", "success", f"Stored as {target_path}")

    if process_now:
        process_paper(
            paper_id,
            enable_llm=enable_llm,
            preloaded_text=first_text_bundle,
            progress_callback=progress_callback,
        )
    else:
        _notify(progress_callback, "done", "Imported without processing")

    return ImportResult(paper_id=paper_id, stored_path=target_path, metadata=metadata)


def process_paper(
    paper_id: str,
    enable_llm: bool = True,
    preloaded_text: SectionBundle | None = None,
    progress_callback: ProgressCallback | None = None,
) -> None:
    from core.matrix_builder import build_matrix_for_paper

    paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
    if not paper:
        raise ValueError(f"Paper not found: {paper_id}")
    pdf_path = Path(paper["stored_path"])
    metadata = _paper_metadata_from_row(paper)

    try:
        _update_status(paper_id, "processing")
        _notify(progress_callback, "process", "Processing paper")
        log_step(paper_id, "process", "started", "Processing started")

        _notify(progress_callback, "sections", "Extracting and splitting text")
        bundle = preloaded_text or extract_pdf_text(str(pdf_path), paper_id=paper_id)
        bundle = parse_sections(bundle)
        if not metadata.abstract and bundle.abstract:
            metadata.abstract = bundle.abstract[:3000]
            _insert_or_replace_paper(metadata)
        _save_sections(paper_id, bundle)
        log_step(paper_id, "text_sections", "success", f"Saved {len(bundle.full_text)} text chars")

        try:
            if enable_llm:
                _notify(progress_callback, "summary", "Calling LLM for Chinese summary")
                summary = summarize_paper(metadata, bundle.full_text)
                save_summary(paper_id, summary)
                log_step(paper_id, "summary", "success", "Summary saved")
            else:
                log_step(paper_id, "summary", "skipped", "LLM disabled")
        except Exception as exc:
            log_step(paper_id, "summary", "warning", str(exc))

        try:
            _notify(progress_callback, "figures", "Extracting figure-board screenshots")
            figures = extract_figures(pdf_path, paper_id, bundle.pages, enable_llm=enable_llm)
            build_figure_board(paper_id, metadata.title, figures)
            log_step(paper_id, "figures", "success", f"{len(figures)} figure images extracted")
        except Exception as exc:
            log_step(paper_id, "figures", "warning", str(exc))

        try:
            _notify(progress_callback, "matrix", "Updating literature matrix")
            build_matrix_for_paper(paper_id, enable_llm=enable_llm)
        except Exception as exc:
            log_step(paper_id, "matrix", "warning", f"LLM matrix failed, using basic row: {exc}")
            build_matrix_for_paper(paper_id, enable_llm=False)
        log_step(paper_id, "matrix", "success", "Matrix row updated")

        _update_status(paper_id, "done")
        _notify(progress_callback, "done", "Done")
    except Exception as exc:
        _update_status(paper_id, "failed", str(exc))
        log_step(paper_id, "process", "error", str(exc))
        raise


def find_incoming_pdfs() -> list[Path]:
    settings = get_settings()
    seen: set[Path] = set()
    pdfs: list[Path] = []
    for pattern in ("*.pdf", "*.PDF"):
        for pdf_path in settings.incoming_dir.rglob(pattern):
            resolved = pdf_path.resolve()
            if resolved not in seen and pdf_path.is_file():
                seen.add(resolved)
                pdfs.append(pdf_path)
    return sorted(pdfs, key=lambda path: str(path).lower())


def import_incoming(
    enable_llm: bool = True,
    process_now: bool = True,
    group_name: str = DEFAULT_GROUP,
    progress_callback: Callable[[int, int, Path, str, str], None] | None = None,
) -> list[ImportResult]:
    results = []
    pdfs = find_incoming_pdfs()
    total = len(pdfs)
    for idx, pdf_path in enumerate(pdfs, start=1):
        def callback(step: str, message: str, *, _idx: int = idx, _total: int = total, _path: Path = pdf_path) -> None:
            if progress_callback:
                progress_callback(_idx, _total, _path, step, message)

        try:
            results.append(
                import_pdf(
                    pdf_path,
                    process_now=process_now,
                    enable_llm=enable_llm,
                    group_name=group_name,
                    progress_callback=callback,
                )
            )
        except Exception as exc:
            log_step(None, "incoming_import", "error", f"{pdf_path}: {exc}")
    return results


def delete_paper(paper_id: str, delete_files: bool = True) -> None:
    settings = get_settings()
    paper = fetch_one("SELECT * FROM papers WHERE paper_id = ?", (paper_id,))
    if not paper:
        return

    if delete_files:
        paths: list[Path] = []
        if paper.get("stored_path"):
            paths.append(Path(paper["stored_path"]))
        if paper.get("stored_filename"):
            paths.append(settings.papers_dir / paper["stored_filename"])
            if paper.get("group_name"):
                paths.append(group_dir(paper["group_name"]) / paper["stored_filename"])

        section = fetch_one("SELECT * FROM sections WHERE paper_id = ?", (paper_id,)) or {}
        for key in ["full_text_path", "sections_json_path"]:
            if section.get(key):
                paths.append(Path(section[key]))

        summary = fetch_one("SELECT * FROM summaries WHERE paper_id = ?", (paper_id,)) or {}
        if summary.get("summary_json_path"):
            paths.append(Path(summary["summary_json_path"]))

        paths.append(settings.summaries_dir / f"{paper_id}.json")
        paths.append(settings.translations_dir / f"{paper_id}.json")
        paths.append(settings.translations_dir / f"{paper_id}.txt")

        for figure in fetch_all("SELECT image_path FROM figures WHERE paper_id = ?", (paper_id,)):
            if figure.get("image_path"):
                paths.append(Path(figure["image_path"]))

        paths.append(settings.figure_boards_dir / f"{paper_id}.html")

        original_name = paper.get("original_filename") or ""
        if original_name:
            paths.extend(settings.incoming_dir.rglob(original_name))

        stored_path = Path(paper["stored_path"]) if paper.get("stored_path") else None
        stored_size = stored_path.stat().st_size if stored_path and stored_path.exists() else None
        if stored_size:
            for candidate in settings.incoming_dir.rglob("*.pdf"):
                try:
                    if candidate.stat().st_size == stored_size:
                        paths.append(candidate)
                except OSError:
                    pass

        for path in set(paths):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

        figure_dir = settings.figures_dir / paper_id
        if figure_dir.exists() and figure_dir.is_dir():
            shutil.rmtree(figure_dir, ignore_errors=True)

    execute("DELETE FROM figures WHERE paper_id = ?", (paper_id,))
    execute("DELETE FROM summaries WHERE paper_id = ?", (paper_id,))
    execute("DELETE FROM sections WHERE paper_id = ?", (paper_id,))
    execute("DELETE FROM matrix WHERE paper_id = ?", (paper_id,))
    execute("DELETE FROM processing_logs WHERE paper_id = ?", (paper_id,))
    execute("DELETE FROM papers WHERE paper_id = ?", (paper_id,))
