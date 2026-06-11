# 小鸡毛文献库

这是一个本地运行的文献管理 MVP，用于导入 PDF 文献、自动重命名、提取基础元数据、抽取全文和章节、提取 PDF 图片、调用 OpenAI 兼容接口生成中文解读，并构建可筛选、可编辑、可导出的文献矩阵。

第一版优先保证流程跑通，复杂元数据补全、图注精确匹配、扫描版 OCR 等能力保留了扩展接口。

## 功能概览

- PDF 上传或从 `incoming_papers/` 扫描导入
- 自动复制到 `library/papers/`
- 按 `年份_第一作者_论文标题前80字符.pdf` 重命名
- SQLite 保存文献、章节、摘要、图片、矩阵和处理日志
- PyMuPDF/pdfplumber 提取文本
- PyMuPDF 提取 PDF 内嵌图片
- 识别常见 `Figure 1`、`Fig. 1`、`图 1` 图注
- 调用 OpenAI 兼容 API 生成中文解读、图像解读和矩阵字段
- Streamlit 本地 Web 界面
- CLI 支持初始化、导入、监听、重处理、构建矩阵和导出
- 文献矩阵导出为 CSV 和 Excel

## 项目结构

```text
literature_manager/
├── app.py
├── main.py
├── requirements.txt
├── README.md
├── .env.example
├── config/
│   └── settings.py
├── database/
│   ├── db.py
│   └── schema.sql
├── core/
│   ├── importer.py
│   ├── renamer.py
│   ├── metadata.py
│   ├── pdf_text.py
│   ├── section_parser.py
│   ├── figure_extractor.py
│   ├── summarizer.py
│   ├── matrix_builder.py
│   ├── exporter.py
│   └── watcher.py
├── llm/
│   ├── client.py
│   └── prompts.py
├── models/
│   └── schemas.py
├── utils/
│   ├── file_utils.py
│   ├── text_utils.py
│   └── logging_utils.py
├── library/
├── incoming_papers/
└── exports/
```

## 安装

建议使用 Python 3.11+。

```bash
cd literature_manager
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

macOS/Linux 激活命令：

```bash
source .venv/bin/activate
```

## 环境变量

复制示例配置：

```bash
copy .env.example .env
```

macOS/Linux：

```bash
cp .env.example .env
```

编辑 `.env`：

```env
OPENAI_API_KEY=your_api_key_here
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini

LIBRARY_DIR=./library
INCOMING_DIR=./incoming_papers
DATABASE_PATH=./literature.db
```

如果暂时不配置 `OPENAI_API_KEY`，系统仍可完成导入、重命名、文本提取、图片提取和基础矩阵；中文解读会被跳过或保存为未配置提示。

## 初始化

```bash
python main.py init
```

该命令会创建目录并初始化 SQLite 数据库。

## 启动 Web 界面

```bash
streamlit run app.py
```

Windows 下想一键隐藏 PowerShell/CMD 窗口启动，可以双击：

```text
start_app_hidden.vbs
```

需要关闭后台运行的 Streamlit 时，双击：

```text
stop_app.bat
```

## 分享版与迁移

本项目支持两种分享方式：上传到 GitHub 的源码版，以及复制到其他电脑直接运行的便携版。

### 上传到 GitHub

仓库已经提供 `.gitignore`，默认不会上传你的隐私数据，包括：

- `.env`
- `literature.db`
- `library/` 中的 PDF、翻译、摘要、图片、AI 对话和任务缓存
- `incoming_papers/`
- `exports/`
- `.venv/`、`__pycache__/`

第一次上传可以执行：

```bash
git init
git add .
git commit -m "Initial release"
git branch -M main
git remote add origin https://github.com/你的用户名/你的仓库名.git
git push -u origin main
```

上传前建议检查：

```bash
git status
git check-ignore -v .env literature.db library incoming_papers exports
```

### 制作可复制分享包

Windows 下运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\make_share_package.ps1
```

生成文件：

```text
dist/xiaojimao_literature_manager_share.zip
```

这个 zip 不包含你的 API Key、数据库、PDF、翻译缓存、聊天记录和导出文件。把 zip 发给别人，对方解压后双击：

```text
portable_start.bat
```

首次运行会自动：

1. 创建 `.env`；
2. 创建 `.venv` 虚拟环境；
3. 安装依赖；
4. 初始化数据库和目录；
5. 启动本地网页。

如果希望隐藏命令行窗口，可以双击：

```text
portable_start_hidden.vbs
```

注意：新电脑需要先安装 Python 3.11+，并勾选 “Add python.exe to PATH”。

### 小狗图片

页面会读取 `assets/dogs/` 中的图片作为线条小狗元素。可以在“设置 → 线条小狗元素”中上传图片，也可以手动把图片放入：

```text
assets/dogs/
```

第一张用于侧边栏，第二张用于右下角装饰；如果只有一张，两处会使用同一张。

Web 页面包含：

- 导入文献：上传 PDF 或扫描 `incoming_papers/`
- 文献库：检索标题、作者、关键词、DOI
- 文献详情：查看元数据、中文解读、章节文本、图片、矩阵字段和日志
- 论文组图：按文章查看图片、图注和中文解释
- 文献矩阵：筛选、编辑 notes/tags/reading_priority/relevance_score，并导出
- 设置：查看路径和 API 配置，测试 API

## CLI 用法

初始化：

```bash
python main.py init
```

导入单个 PDF 并完整处理：

```bash
python main.py import ./example.pdf
```

导入但跳过大模型：

```bash
python main.py import ./example.pdf --no-llm
```

只复制和登记，不立即处理：

```bash
python main.py import ./example.pdf --no-process
```

扫描 incoming 文件夹：

```bash
python main.py import-incoming
```

监听 incoming 文件夹，新 PDF 出现后自动处理：

```bash
python main.py watch ./incoming_papers
```

重新处理某篇文献：

```bash
python main.py process --paper-id PAPER_ID
```

构建文献矩阵：

```bash
python main.py build-matrix
```

使用大模型补全文献矩阵字段：

```bash
python main.py build-matrix --with-llm
```

导出矩阵：

```bash
python main.py export
```

输出文件：

```text
exports/literature_matrix.csv
exports/literature_matrix.xlsx
```

## 数据库存储

SQLite schema 位于 `database/schema.sql`，包含：

- `papers`：基础元数据和处理状态
- `sections`：全文路径、章节路径和章节文本
- `summaries`：大模型 prompt、原始输出和 JSON 解读
- `figures`：图片路径、页码、图注和图像解读
- `matrix`：文献矩阵字段
- `processing_logs`：处理日志

## 文件输出

```text
library/papers/             重命名后的 PDF
library/texts/{paper_id}.txt
library/sections/{paper_id}.json
library/summaries/{paper_id}.json
library/figures/{paper_id}/
library/figure_boards/{paper_id}.html
exports/literature_matrix.csv
exports/literature_matrix.xlsx
```

## 稳定性策略

系统对常见失败做了降级处理：

- PDF 无法读取：记录日志并标记失败
- 扫描版无文本：保存空文本，后续可扩展 OCR
- DOI 缺失：使用 PDF metadata 和首页文本推断
- Crossref 网络不可用：自动跳过
- 大模型未配置或调用失败：不影响基础导入流程
- 图片或图注识别失败：保存可提取图片，图注留空
- 文件名重复：自动追加 `_001`、`_002`
- 每个步骤都会写入 `processing_logs`

## 当前 MVP 的边界

- 图注和图片的对应关系采用页内顺序近似匹配，不保证所有期刊版式都准确。
- PDF 扫描版暂未集成 OCR，可后续接入 Tesseract、PaddleOCR 或云 OCR。
- Crossref 查询只在识别到 DOI 时启用，且网络失败会静默降级。
- LLM 解读基于截断后的论文文本，超长论文不会把全文一次性送入模型。
- 设置页目前展示 `.env` 配置，不直接在网页写入 API Key。

## 后续扩展方向

- OCR 支持扫描版 PDF
- 更强的版面分析和图注-图片定位
- Semantic Scholar、arXiv、PubMed 元数据补全
- PDF 原文阅读器和页码级引用定位
- 多轮 LLM 分块总结，支持超长论文完整解读
- 标签体系、项目文件夹、阅读状态和引用管理
- Zotero/BibTeX/RIS 导入导出
- 后台任务队列，避免长时间处理阻塞 Streamlit
