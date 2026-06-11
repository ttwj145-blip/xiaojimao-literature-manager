from __future__ import annotations

from database.db import execute


def log_step(paper_id: str | None, step: str, status: str, message: str) -> None:
    execute(
        "INSERT INTO processing_logs (paper_id, step, status, message) VALUES (?, ?, ?, ?)",
        (paper_id, step, status, message[:4000]),
    )
