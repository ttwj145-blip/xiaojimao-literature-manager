from __future__ import annotations

import json
from pathlib import Path

from config.settings import get_settings
from database.db import execute
from llm.client import LLMClient
from llm.prompts import paper_summary_prompt
from models.schemas import LLMResult, PaperMetadata
from utils.text_utils import compact_text


def summarize_paper(metadata: PaperMetadata, full_text: str) -> LLMResult:
    prompt = paper_summary_prompt(metadata.model_dump(), compact_text(full_text, 24000))
    return LLMClient().complete_json(prompt)


def save_summary(paper_id: str, result: LLMResult) -> Path:
    settings = get_settings()
    path = settings.summaries_dir / f"{paper_id}.json"
    payload = result.parsed_json or {"raw_response": result.raw_response}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    execute(
        """
        INSERT OR REPLACE INTO summaries
        (paper_id, summary_json_path, prompt, raw_response, summary_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            paper_id,
            str(path),
            result.prompt,
            result.raw_response,
            json.dumps(payload, ensure_ascii=False),
        ),
    )
    return path
