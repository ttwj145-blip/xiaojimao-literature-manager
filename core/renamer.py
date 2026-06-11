from __future__ import annotations

from pathlib import Path

from models.schemas import PaperMetadata
from utils.file_utils import sanitize_filename_part, unique_path


def build_pdf_filename(metadata: PaperMetadata, original_filename: str, target_dir: Path) -> Path:
    if metadata.year or metadata.first_author or metadata.title:
        year = sanitize_filename_part(metadata.year or "UnknownYear")
        author = sanitize_filename_part(metadata.first_author or "UnknownAuthor", max_length=40)
        title = sanitize_filename_part(metadata.title or Path(original_filename).stem, max_length=80)
        name = f"{year}_{author}_{title}.pdf"
    else:
        fallback = sanitize_filename_part(Path(original_filename).stem, max_length=100)
        name = f"UnknownYear_UnknownAuthor_{fallback}.pdf"
    return unique_path(target_dir / name)
