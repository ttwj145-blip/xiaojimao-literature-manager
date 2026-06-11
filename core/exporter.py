from __future__ import annotations

from pathlib import Path

import pandas as pd

from config.settings import get_settings
from core.matrix_builder import load_matrix_df


def export_matrix() -> tuple[Path, Path]:
    settings = get_settings()
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    df = load_matrix_df()
    csv_path = settings.exports_dir / "literature_matrix.csv"
    xlsx_path = settings.exports_dir / "literature_matrix.xlsx"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="literature_matrix")
    return csv_path, xlsx_path
