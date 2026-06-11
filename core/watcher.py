from __future__ import annotations

import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from core.importer import import_pdf
from utils.logging_utils import log_step


class PDFHandler(FileSystemEventHandler):
    def __init__(self, enable_llm: bool = True) -> None:
        self.enable_llm = enable_llm

    def on_created(self, event) -> None:
        if event.is_directory:
            return
        path = Path(event.src_path)
        if path.suffix.lower() != ".pdf":
            return
        time.sleep(1)
        try:
            import_pdf(path, process_now=True, enable_llm=self.enable_llm)
        except Exception as exc:
            log_step(None, "watcher", "error", f"{path}: {exc}")


def watch_folder(folder: str | Path, enable_llm: bool = True) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    observer = Observer()
    observer.schedule(PDFHandler(enable_llm=enable_llm), str(folder), recursive=False)
    observer.start()
    print(f"Watching {folder.resolve()} for PDF files. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
