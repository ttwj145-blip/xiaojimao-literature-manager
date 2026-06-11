from __future__ import annotations

import json
from typing import Any

from openai import OpenAI

from config.settings import get_settings
from models.schemas import LLMResult
from utils.text_utils import find_json_object


class LLMClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.enabled = bool(self.settings.openai_api_key)
        self.client = None
        if self.enabled:
            self.client = OpenAI(
                api_key=self.settings.openai_api_key,
                base_url=self.settings.openai_base_url,
                timeout=float(getattr(self.settings, "openai_timeout_seconds", 120.0) or 120.0),
            )

    @staticmethod
    def _extract_raw_response(response: Any) -> str:
        if isinstance(response, str):
            return response

        if isinstance(response, dict):
            choices = response.get("choices") or []
            if choices:
                first = choices[0]
                message = first.get("message") if isinstance(first, dict) else None
                if isinstance(message, dict):
                    return str(message.get("content") or "{}")
                if isinstance(first, dict):
                    return str(first.get("text") or "{}")
            return json.dumps(response, ensure_ascii=False)

        choices = getattr(response, "choices", None)
        if choices:
            first = choices[0]
            message = getattr(first, "message", None)
            content = getattr(message, "content", None)
            if content is not None:
                return str(content)
            text = getattr(first, "text", None)
            if text is not None:
                return str(text)

        try:
            return response.model_dump_json()
        except Exception:
            return str(response)

    def complete_json(self, prompt: str, temperature: float = 0.2) -> LLMResult:
        if not self.enabled or self.client is None:
            return LLMResult(
                prompt=prompt,
                raw_response='{"error": "OPENAI_API_KEY is not configured; LLM call skipped"}',
                parsed_json={},
            )

        messages = [
            {
                "role": "system",
                "content": "You are a rigorous research paper reading assistant. Output valid JSON only.",
            },
            {"role": "user", "content": prompt},
        ]

        try:
            response = self.client.chat.completions.create(
                model=self.settings.openai_model,
                messages=messages,
                temperature=temperature,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            try:
                response = self.client.chat.completions.create(
                    model=self.settings.openai_model,
                    messages=messages,
                    temperature=temperature,
                )
            except Exception as fallback_exc:
                raw_error = json.dumps(
                    {
                        "error": "LLM API call failed",
                        "detail": str(fallback_exc),
                        "first_attempt": str(exc),
                    },
                    ensure_ascii=False,
                )
                return LLMResult(prompt=prompt, raw_response=raw_error, parsed_json=find_json_object(raw_error))

        raw = self._extract_raw_response(response)
        parsed = find_json_object(raw)
        if not parsed:
            parsed = {"raw_response": raw}
        return LLMResult(prompt=prompt, raw_response=raw, parsed_json=parsed)


def safe_json_list(value: Any) -> str:
    if isinstance(value, list):
        return "; ".join(str(item) for item in value if item)
    return str(value or "")
