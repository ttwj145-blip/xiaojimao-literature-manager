from __future__ import annotations

import re
import shutil
from pathlib import Path


ILLEGAL_FILENAME_CHARS = r'<>:"/\|?*'


def sanitize_filename_part(value: str, max_length: int | None = None) -> str:
    cleaned = value.strip()
    for char in ILLEGAL_FILENAME_CHARS:
        cleaned = cleaned.replace(char, " ")
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("._ ")
    cleaned = cleaned or "Unknown"
    if max_length and len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip("._ ")
    return cleaned


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for index in range(1, 10000):
        candidate = path.with_name(f"{stem}_{index:03d}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Unable to find unique path for {path}")


def copy_to_unique_path(source: Path, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    final_path = unique_path(destination)
    shutil.copy2(source, final_path)
    return final_path
