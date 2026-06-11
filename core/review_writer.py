from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from config.settings import get_settings
from database.db import fetch_all, fetch_one
from llm.client import LLMClient
from utils.file_utils import sanitize_filename_part
from utils.text_utils import compact_text


def review_dir() -> Path:
    settings = get_settings()
    path = getattr(settings, "reviews_dir", settings.library_dir / "reviews")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _load_summary(paper_id: str) -> dict[str, Any]:
    row = fetch_one("SELECT summary_json FROM summaries WHERE paper_id = ?", (paper_id,))
    if not row or not row.get("summary_json"):
        return {}
    try:
        return json.loads(row["summary_json"])
    except json.JSONDecodeError:
        return {}


def _load_text_excerpt(paper_id: str, max_chars: int = 4500) -> str:
    row = fetch_one("SELECT full_text_path FROM sections WHERE paper_id = ?", (paper_id,))
    if not row or not row.get("full_text_path"):
        return ""
    path = Path(row["full_text_path"])
    if not path.exists():
        return ""
    return compact_text(path.read_text(encoding="utf-8", errors="ignore"), max_chars)


def load_review_sources(paper_ids: list[str]) -> list[dict[str, Any]]:
    if not paper_ids:
        return []
    placeholders = ",".join(["?"] * len(paper_ids))
    rows = fetch_all(
        f"""
        SELECT p.paper_id, p.title, p.authors, p.first_author, p.year, p.journal, p.doi,
               p.abstract, p.keywords, COALESCE(NULLIF(p.group_name, ''), '未分组') AS group_name,
               m.research_field, m.research_question, m.method_type, m.sample_type,
               m.data_type, m.model_system, m.key_methods, m.main_findings, m.innovation,
               m.limitations, m.future_directions, m.keywords_cn, m.notes, m.tags
        FROM papers p
        LEFT JOIN matrix m ON m.paper_id = p.paper_id
        WHERE p.paper_id IN ({placeholders})
        """,
        tuple(paper_ids),
    )
    by_id = {row["paper_id"]: row for row in rows}
    sources: list[dict[str, Any]] = []
    for paper_id in paper_ids:
        row = by_id.get(paper_id)
        if not row:
            continue
        item = dict(row)
        item["summary"] = _load_summary(paper_id)
        item["text_excerpt"] = _load_text_excerpt(paper_id)
        sources.append(item)
    return sources


def review_prompt(topic: str, review_type: str, sources: list[dict[str, Any]], extra_instruction: str = "") -> str:
    compact_sources = []
    for idx, source in enumerate(sources, start=1):
        compact_sources.append(
            {
                "ref_id": idx,
                "paper_id": source.get("paper_id"),
                "title": source.get("title"),
                "authors": source.get("authors"),
                "year": source.get("year"),
                "journal": source.get("journal"),
                "doi": source.get("doi"),
                "group": source.get("group_name"),
                "abstract": compact_text(source.get("abstract") or "", 1800),
                "summary": source.get("summary") or {},
                "matrix": {
                    "research_field": source.get("research_field"),
                    "research_question": source.get("research_question"),
                    "method_type": source.get("method_type"),
                    "sample_type": source.get("sample_type"),
                    "data_type": source.get("data_type"),
                    "model_system": source.get("model_system"),
                    "key_methods": source.get("key_methods"),
                    "main_findings": source.get("main_findings"),
                    "innovation": source.get("innovation"),
                    "limitations": source.get("limitations"),
                    "future_directions": source.get("future_directions"),
                    "notes": source.get("notes"),
                    "tags": source.get("tags"),
                },
                "text_excerpt": source.get("text_excerpt"),
            }
        )

    return f"""
请基于给定文献材料，为中文科研人员撰写一版结构化综述草稿。

硬性要求：
1. 只基于下方文献材料，不要编造没有来源的信息。
2. 对关键结论请用 [1]、[2] 这样的编号标注来源，编号对应 sources 中的 ref_id。
3. 如果证据不足，请明确写“现有上传文献证据不足”。
4. 输出必须是合法 JSON，不要输出 Markdown 代码块。
5. review_markdown 字段中写完整 Markdown 综述正文。

综述主题：{topic or "请根据所选文献自行概括主题"}
综述类型：{review_type}
额外要求：{extra_instruction or "无"}

输出 JSON：
{{
  "title": "综述标题",
  "abstract": "中文摘要",
  "outline": ["一级标题1", "一级标题2"],
  "key_points": ["要点1", "要点2"],
  "evidence_gaps": ["证据空白1", "证据空白2"],
  "review_markdown": "# 标题\\n\\n完整综述正文",
  "references": [
    {{"ref_id": 1, "paper_id": "", "citation": "作者 年份 题名"}}
  ]
}}

sources:
{json.dumps(compact_sources, ensure_ascii=False)}
""".strip()


NATURE_REVIEW_RULES = """
Nature 风格写作约束：
1. 先建立 field-scale need，再收束到 unresolved bottleneck。
2. 按技术主题组织文献，不按论文逐篇罗列。
3. 每个主要判断都要贴近证据，并用 [ref_id] 标注来源。
4. 使用有边界的动词：表明、提示、支持、可能，而不是夸大为证明一切。
5. 明确 evidence gap、boundary condition 和 future work。
6. 若证据不足，不补写结论，直接写“现有上传文献证据不足”。
""".strip()


def _llm_json(prompt: str, temperature: float = 0.25) -> dict[str, Any]:
    result = LLMClient().complete_json(prompt, temperature=temperature)
    data = result.parsed_json or {}
    data["prompt"] = prompt
    data["raw_response"] = result.raw_response
    return data


def build_evidence_table(topic: str, paper_ids: list[str], extra_instruction: str = "") -> dict[str, Any]:
    sources = load_review_sources(paper_ids)
    if not sources:
        raise ValueError("请至少选择一篇文献")
    prompt = f"""
请把所选文献整理成综述写作证据表。只基于给定材料，不要编造。
{NATURE_REVIEW_RULES}

主题：{topic or "根据文献自动概括"}
额外要求：{extra_instruction or "无"}

输出合法 JSON：
{{
  "working_title": "",
  "central_question": "",
  "topic_clusters": [
    {{"cluster": "主题簇名称", "papers": [1, 2], "shared_claim": "", "differences": "", "evidence_strength": "强/中/弱"}}
  ],
  "evidence_table": [
    {{"ref_id": 1, "paper_id": "", "main_claim": "", "methods": "", "key_evidence": "", "limitations": "", "use_in_review": ""}}
  ],
  "evidence_gaps": [""]
}}

sources:
{json.dumps([{**source, "ref_id": idx} for idx, source in enumerate(sources, 1)], ensure_ascii=False)}
""".strip()
    data = _llm_json(prompt, temperature=0.15)
    data["sources"] = sources
    return data


def build_review_outline(
    topic: str,
    review_type: str,
    paper_ids: list[str],
    evidence: dict[str, Any] | None = None,
    extra_instruction: str = "",
) -> dict[str, Any]:
    sources = load_review_sources(paper_ids)
    evidence_payload = evidence or {}
    prompt = f"""
请根据证据表生成综述大纲。大纲需要适合中文科研人员阅读，并符合 Nature 风格的论证顺序。
{NATURE_REVIEW_RULES}

综述主题：{topic or evidence_payload.get("working_title") or "根据文献自动概括"}
综述类型：{review_type}
额外要求：{extra_instruction or "无"}

输出合法 JSON：
{{
  "title": "",
  "one_sentence_argument": "In [system/problem], uploaded studies suggest/show ... with boundary ...",
  "outline": [
    {{"heading": "", "paragraph_job": "context/gap/evidence/comparison/limitation/future", "key_message": "", "supporting_refs": [1, 2]}}
  ],
  "claim_evidence_map": [
    {{"claim": "", "evidence_refs": [1], "status": "supported/needs evidence", "boundary": ""}}
  ],
  "missing_inputs": [""]
}}

证据表：
{json.dumps(evidence_payload, ensure_ascii=False)}

sources:
{json.dumps([{**source, "ref_id": idx} for idx, source in enumerate(sources, 1)], ensure_ascii=False)}
""".strip()
    return _llm_json(prompt, temperature=0.2)


def relink_review_outline(
    topic: str,
    review_type: str,
    paper_ids: list[str],
    outline: dict[str, Any],
    evidence: dict[str, Any] | None = None,
    extra_instruction: str = "",
) -> dict[str, Any]:
    sources = load_review_sources(paper_ids)
    prompt = f"""
请根据用户修改后的综述大纲，重新识别每个大纲段落应对应哪些上传文献。
{NATURE_REVIEW_RULES}

任务要求：
1. 尽量保留用户修改后的标题、段落结构和核心表述。
2. 只根据 sources 中的文献材料，为每个 outline 条目更新 supporting_refs。
3. supporting_refs 只能使用 sources 里的 ref_id 数字；不要引用未上传文献。
4. 如果某个段落缺少支持文献，supporting_refs 写 []，并在 missing_inputs 说明需要补什么文献。
5. 输出合法 JSON，不要 Markdown 代码块。

综述主题：{topic or outline.get("title") or "根据文献自动概括"}
综述类型：{review_type}
额外要求：{extra_instruction or "无"}

输出 JSON：
{{
  "title": "",
  "one_sentence_argument": "",
  "outline": [
    {{"heading": "", "paragraph_job": "context/gap/evidence/comparison/limitation/future", "key_message": "", "supporting_refs": [1, 2]}}
  ],
  "claim_evidence_map": [
    {{"claim": "", "evidence_refs": [1], "status": "supported/needs evidence", "boundary": ""}}
  ],
  "missing_inputs": [""]
}}

用户修改后的大纲：
{json.dumps(outline, ensure_ascii=False)}

已有证据表：
{json.dumps(evidence or {}, ensure_ascii=False)}

sources:
{json.dumps([{**source, "ref_id": idx} for idx, source in enumerate(sources, 1)], ensure_ascii=False)}
""".strip()
    return _llm_json(prompt, temperature=0.12)


def draft_review_from_outline(
    topic: str,
    review_type: str,
    paper_ids: list[str],
    outline: dict[str, Any],
    evidence: dict[str, Any] | None = None,
    extra_instruction: str = "",
) -> dict[str, Any]:
    sources = load_review_sources(paper_ids)
    prompt = f"""
请根据大纲撰写完整中文综述草稿，输出 Markdown 正文。
{NATURE_REVIEW_RULES}

写作要求：
1. 按主题综合，不逐篇流水账。
2. 每个核心判断后使用 [ref_id] 标注来源。
3. 结尾必须包含“局限性与未来方向”。
4. 不要虚构未上传文献。

综述主题：{topic or outline.get("title") or "根据文献自动概括"}
综述类型：{review_type}
额外要求：{extra_instruction or "无"}

输出合法 JSON：
{{
  "title": "",
  "abstract": "",
  "review_markdown": "# 标题\\n\\n正文",
  "references": [
    {{"ref_id": 1, "paper_id": "", "citation": ""}}
  ]
}}

大纲：
{json.dumps(outline, ensure_ascii=False)}

证据表：
{json.dumps(evidence or {}, ensure_ascii=False)}

sources:
{json.dumps([{**source, "ref_id": idx} for idx, source in enumerate(sources, 1)], ensure_ascii=False)}
""".strip()
    data = _llm_json(prompt, temperature=0.25)
    _save_review_markdown(data, topic)
    return data


def audit_review_nature_style(review_markdown: str, outline: dict[str, Any] | None = None) -> dict[str, Any]:
    prompt = f"""
请按 Nature 风格写作原则检查下面的中文综述草稿。
{NATURE_REVIEW_RULES}

输出合法 JSON：
{{
  "overall_assessment": "",
  "claim_evidence_risks": [""],
  "structure_issues": [""],
  "overclaiming": [""],
  "revision_plan": [""],
  "revised_abstract": ""
}}

大纲：
{json.dumps(outline or {}, ensure_ascii=False)}

综述草稿：
{review_markdown}
""".strip()
    return _llm_json(prompt, temperature=0.1)


def _save_review_markdown(data: dict[str, Any], topic: str = "") -> None:
    title = str(data.get("title") or topic or "literature_review")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{stamp}_{sanitize_filename_part(title, max_length=80)}.md"
    path = review_dir() / filename
    markdown = str(data.get("review_markdown") or "")
    if not markdown.strip():
        markdown = f"# {title}\n\n暂无可用综述正文。"
    path.write_text(markdown, encoding="utf-8")
    data["review_path"] = str(path)


def write_review(topic: str, review_type: str, paper_ids: list[str], extra_instruction: str = "") -> dict[str, Any]:
    sources = load_review_sources(paper_ids)
    if not sources:
        raise ValueError("请至少选择一篇文献")

    prompt = review_prompt(topic, review_type, sources, extra_instruction)
    result = LLMClient().complete_json(prompt, temperature=0.25)
    data = result.parsed_json or {}
    if "error" in data:
        data.setdefault("review_markdown", "大模型 API 未配置或调用失败，无法生成综述。")

    _save_review_markdown(data, topic)

    data["prompt"] = prompt
    data["raw_response"] = result.raw_response
    data["paper_count"] = len(sources)
    return data
