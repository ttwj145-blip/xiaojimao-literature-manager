from __future__ import annotations

import json


COMMON_RULES = """
你只能基于论文原文、图注或提供的上下文作答。
不确定的信息请写“文中未明确说明”或“不确定”，不要编造。
输出必须是合法 JSON，不要输出 Markdown，不要添加 JSON 之外的解释。
""".strip()


def metadata_prompt(first_page_text: str) -> str:
    return f"""
请从以下论文首页文本中提取基础元数据。
{COMMON_RULES}

JSON 字段：
{{
  "title": "",
  "authors": [],
  "first_author": "",
  "year": "",
  "journal": "",
  "doi": "",
  "abstract": "",
  "keywords": []
}}

论文首页文本：
{first_page_text}
""".strip()


def paper_summary_prompt(metadata: dict, text: str) -> str:
    return f"""
请为中文科研人员生成这篇论文的结构化快速解读。
{COMMON_RULES}

论文元数据：
{json.dumps(metadata, ensure_ascii=False)}

必须输出以下 JSON：
{{
  "title_cn": "中文标题",
  "one_sentence_summary": "一句话总结",
  "background": "研究背景",
  "research_question": "研究问题",
  "hypothesis": "研究假设",
  "methods": "研究方法",
  "data": "使用的数据或样本",
  "main_results": ["主要结果1", "主要结果2", "主要结果3"],
  "conclusion": "结论",
  "innovation": "创新点",
  "limitations": ["局限性1", "局限性2"],
  "future_directions": ["未来方向1", "未来方向2"],
  "keywords_cn": ["关键词1", "关键词2"],
  "reading_difficulty": "低/中/高",
  "recommended_reading_order": ["建议先看摘要", "再看图1", "再看结果部分"],
  "take_home_message": "最重要的启发"
}}

论文原文节选：
{text}
""".strip()


def figure_prompt(figure_label: str, caption: str, context: str) -> str:
    return f"""
请根据图注和论文上下文解释论文图片。
{COMMON_RULES}

输出 JSON：
{{
  "figure_label": "{figure_label}",
  "caption_cn": "中文图注翻译",
  "what_it_shows": "这张图展示了什么",
  "key_observation": "关键观察结果",
  "relation_to_paper": "这张图与论文核心结论的关系"
}}

原始图注：
{caption}

论文上下文：
{context}
""".strip()


def matrix_prompt(metadata: dict, summary: dict, text: str) -> str:
    return f"""
请提取文献矩阵字段。
{COMMON_RULES}
其中：
- principle：用中文概括这篇论文的核心机制、原理或方法学逻辑；如果文中没有明确说明，写“文中未明确说明”。
- borrowable_insights：用中文概括这篇论文对后续课题设计、实验设计、写作逻辑、图表组织或方法选择中值得借鉴的地方；只基于论文原文，不要泛泛发挥。

论文元数据：
{json.dumps(metadata, ensure_ascii=False)}

已有中文解读：
{json.dumps(summary, ensure_ascii=False)}

输出 JSON：
{{
  "research_field": "",
  "research_question": "",
  "principle": "",
  "method_type": "",
  "sample_type": "",
  "data_type": "",
  "model_system": "",
  "key_methods": "",
  "main_findings": "",
  "innovation": "",
  "borrowable_insights": "",
  "limitations": "",
  "future_directions": "",
  "keywords_cn": [],
  "reading_priority": "低/中/高",
  "relevance_score": 0,
  "tags": []
}}

论文原文节选：
{text}
""".strip()


def chinese_title_prompt(title: str, abstract: str) -> str:
    return f"""
请为论文标题生成准确中文译名。
{COMMON_RULES}
输出 JSON：{{"title_cn": ""}}

英文标题：{title}
摘要：{abstract}
""".strip()


def tags_prompt(metadata: dict, summary: dict) -> str:
    return f"""
请为这篇论文推荐 3-8 个中文标签。
{COMMON_RULES}
输出 JSON：{{"tags": []}}

论文元数据：
{json.dumps(metadata, ensure_ascii=False)}

中文解读：
{json.dumps(summary, ensure_ascii=False)}
""".strip()
