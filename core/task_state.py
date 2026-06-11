from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from config.settings import get_settings


def _status_path(job_id: str = "import") -> Path:
    settings = get_settings()
    settings.tasks_dir.mkdir(parents=True, exist_ok=True)
    return settings.tasks_dir / f"{job_id}_status.json"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def write_task_status(job_id: str = "import", **updates: Any) -> dict[str, Any]:
    path = _status_path(job_id)
    current = read_task_status(job_id)
    current.update(updates)
    current["updated_at"] = _now()
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)
    return current


def read_task_status(job_id: str = "import") -> dict[str, Any]:
    path = _status_path(job_id)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def start_task(job_id: str = "import", total: int = 0, label: str = "") -> dict[str, Any]:
    return write_task_status(
        job_id,
        status="running",
        label=label,
        total=total,
        current=0,
        progress=0,
        step="start",
        message="准备开始",
        cancel_requested=False,
        results=[],
        started_at=_now(),
        finished_at="",
    )


def finish_task(
    job_id: str = "import",
    status: str = "done",
    message: str = "完成",
    progress: float | None = None,
) -> dict[str, Any]:
    current = read_task_status(job_id)
    if progress is None:
        progress = 1 if status == "done" else float(current.get("progress") or 0)
    return write_task_status(
        job_id,
        status=status,
        progress=progress,
        step=status,
        message=message,
        finished_at=_now(),
    )


def request_cancel_task(job_id: str = "import") -> dict[str, Any]:
    current = read_task_status(job_id)
    if current.get("status") in {"done", "failed", "cancelled"}:
        return current
    return write_task_status(
        job_id,
        status="cancelling",
        cancel_requested=True,
        step="cancelling",
        message="正在取消，当前步骤结束后停止",
    )


def cancel_task_now(job_id: str = "import", message: str = "已取消") -> dict[str, Any]:
    current = read_task_status(job_id)
    if current.get("status") in {"done", "failed", "cancelled"}:
        return current
    return write_task_status(
        job_id,
        status="cancelled",
        cancel_requested=True,
        step="cancelled",
        message=message,
        finished_at=_now(),
    )


def is_cancel_requested(job_id: str = "import") -> bool:
    return bool(read_task_status(job_id).get("cancel_requested"))


def clear_task(job_id: str = "import") -> None:
    _status_path(job_id).unlink(missing_ok=True)
