from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from config.settings import get_settings


SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def get_connection() -> sqlite3.Connection:
    settings = get_settings()
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.database_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db_cursor() -> Iterable[sqlite3.Cursor]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection() as conn:
        conn.executescript(schema)
        paper_columns = {row["name"] for row in conn.execute("PRAGMA table_info(papers)").fetchall()}
        if "group_name" not in paper_columns:
            conn.execute("ALTER TABLE papers ADD COLUMN group_name TEXT DEFAULT '未分组'")
            conn.execute("UPDATE papers SET group_name = '未分组' WHERE group_name IS NULL OR group_name = ''")
        matrix_columns = {row["name"] for row in conn.execute("PRAGMA table_info(matrix)").fetchall()}
        if "group_name" not in matrix_columns:
            conn.execute("ALTER TABLE matrix ADD COLUMN group_name TEXT")
            conn.execute(
                """
                UPDATE matrix
                SET group_name = (
                    SELECT COALESCE(NULLIF(papers.group_name, ''), '未分组')
                    FROM papers
                    WHERE papers.paper_id = matrix.paper_id
                )
                """
            )
        matrix_columns = {row["name"] for row in conn.execute("PRAGMA table_info(matrix)").fetchall()}
        matrix_extra_columns = {
            "principle": "TEXT",
            "borrowable_insights": "TEXT",
        }
        for column_name, column_type in matrix_extra_columns.items():
            if column_name not in matrix_columns:
                conn.execute(f"ALTER TABLE matrix ADD COLUMN {column_name} {column_type}")
        conn.execute(
            """
            INSERT OR IGNORE INTO paper_groups (group_name, description, color)
            VALUES ('未分组', '默认分组', '#fff39c')
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO paper_groups (group_name)
            SELECT DISTINCT COALESCE(NULLIF(group_name, ''), '未分组')
            FROM papers
            """
        )


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def fetch_all(query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [row_to_dict(row) for row in rows if row is not None]


def fetch_one(query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(query, params).fetchone()
    return row_to_dict(row)


def execute(query: str, params: tuple[Any, ...] = ()) -> None:
    with db_cursor() as cur:
        cur.execute(query, params)
