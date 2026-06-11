from __future__ import annotations

import re

from models.schemas import SectionBundle


HEADING_RE = re.compile(
    r"(?im)^\s*(?:\d+(?:\.\d+)*\.?\s+)?"
    r"(?P<heading>abstract|summary|introduction|background|methods?|materials and methods|"
    r"methodology|experimental procedures|results?|discussion|conclusions?|references|bibliography)"
    r"\b\s*[:.\-]?\s*$"
)

INLINE_ABSTRACT_RE = re.compile(
    r"(?is)\babstract\b\s*[:.\-]?\s*(.+?)(?=\n\s*(?:keywords?|introduction|1\.?\s*introduction|background)\b)"
)

SECTION_MAP = {
    "summary": "abstract",
    "abstract": "abstract",
    "background": "introduction",
    "introduction": "introduction",
    "method": "methods",
    "methods": "methods",
    "materials and methods": "methods",
    "methodology": "methods",
    "experimental procedures": "methods",
    "result": "results",
    "results": "results",
    "discussion": "discussion",
    "conclusion": "conclusion",
    "conclusions": "conclusion",
    "references": "references",
    "bibliography": "references",
}


def _normalize_heading(value: str) -> str:
    value = re.sub(r"\s+", " ", value.strip().lower())
    return SECTION_MAP.get(value, "")


def parse_sections(bundle: SectionBundle) -> SectionBundle:
    text = (bundle.full_text or "").replace("\r\n", "\n")
    if not text.strip():
        return bundle

    matches: list[tuple[str, int, int]] = []
    for match in HEADING_RE.finditer(text):
        name = _normalize_heading(match.group("heading"))
        if not name:
            continue
        if matches and name == matches[-1][0] and match.start() - matches[-1][1] < 200:
            continue
        matches.append((name, match.start(), match.end()))

    values: dict[str, str] = {}
    for index, (name, _start, end) in enumerate(matches):
        next_start = matches[index + 1][1] if index + 1 < len(matches) else len(text)
        body = text[end:next_start].strip()
        if len(body) >= 20 and not values.get(name):
            values[name] = body

    if not values.get("abstract"):
        abstract_match = INLINE_ABSTRACT_RE.search(text[:15000])
        if abstract_match:
            values["abstract"] = abstract_match.group(1).strip()

    # Fallback: never leave the section page visually empty when text extraction worked.
    if not any(values.get(key) for key in ["abstract", "introduction", "methods", "results", "discussion", "conclusion"]):
        values["abstract"] = text[:5000].strip()

    bundle.abstract = values.get("abstract", bundle.abstract)
    bundle.introduction = values.get("introduction", bundle.introduction)
    bundle.methods = values.get("methods", bundle.methods)
    bundle.results = values.get("results", bundle.results)
    bundle.discussion = values.get("discussion", bundle.discussion)
    bundle.conclusion = values.get("conclusion", bundle.conclusion)
    bundle.references = values.get("references", bundle.references)
    return bundle
