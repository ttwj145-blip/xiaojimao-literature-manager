from __future__ import annotations

import argparse
from pathlib import Path

from config.settings import get_settings
from database.db import init_db


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Local literature manager")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize database and folders")

    import_parser = sub.add_parser("import", help="Import one PDF")
    import_parser.add_argument("pdf", type=str)
    import_parser.add_argument("--no-llm", action="store_true", help="Skip LLM calls")
    import_parser.add_argument("--no-process", action="store_true", help="Only copy and register the PDF")

    watch_parser = sub.add_parser("watch", help="Watch incoming folder")
    watch_parser.add_argument("folder", nargs="?", default=None)
    watch_parser.add_argument("--no-llm", action="store_true", help="Skip LLM calls")

    incoming_parser = sub.add_parser("import-incoming", help="Import all PDFs from incoming folder")
    incoming_parser.add_argument("--no-llm", action="store_true", help="Skip LLM calls")

    process_parser = sub.add_parser("process", help="Reprocess an imported paper")
    process_parser.add_argument("--paper-id", required=True)
    process_parser.add_argument("--no-llm", action="store_true", help="Skip LLM calls")

    matrix_parser = sub.add_parser("build-matrix", help="Build matrix rows for all papers")
    matrix_parser.add_argument("--with-llm", action="store_true", help="Use LLM for matrix enrichment")

    sub.add_parser("export", help="Export matrix to CSV and Excel")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()

    if args.command == "init":
        settings.ensure_dirs()
        init_db()
        print(f"Initialized database: {settings.database_path.resolve()}")
        return

    init_db()

    if args.command == "import":
        from core.importer import import_pdf

        result = import_pdf(args.pdf, process_now=not args.no_process, enable_llm=not args.no_llm)
        print(f"Imported {result.metadata.original_filename}")
        print(f"paper_id: {result.paper_id}")
        print(f"stored_path: {result.stored_path}")
    elif args.command == "watch":
        from core.watcher import watch_folder

        folder = Path(args.folder) if args.folder else settings.incoming_dir
        watch_folder(folder, enable_llm=not args.no_llm)
    elif args.command == "import-incoming":
        from core.importer import import_incoming

        results = import_incoming(enable_llm=not args.no_llm)
        print(f"Imported {len(results)} PDF(s) from {settings.incoming_dir}")
    elif args.command == "process":
        from core.importer import process_paper

        process_paper(args.paper_id, enable_llm=not args.no_llm)
        print(f"Processed {args.paper_id}")
    elif args.command == "build-matrix":
        from core.matrix_builder import build_matrix

        df = build_matrix(enable_llm=args.with_llm)
        print(f"Matrix rows: {len(df)}")
    elif args.command == "export":
        from core.exporter import export_matrix

        csv_path, xlsx_path = export_matrix()
        print(f"CSV: {csv_path.resolve()}")
        print(f"Excel: {xlsx_path.resolve()}")


if __name__ == "__main__":
    main()
