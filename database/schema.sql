CREATE TABLE IF NOT EXISTS papers (
    paper_id TEXT PRIMARY KEY,
    original_filename TEXT,
    stored_filename TEXT,
    stored_path TEXT,
    title TEXT,
    authors TEXT,
    first_author TEXT,
    year TEXT,
    journal TEXT,
    doi TEXT,
    abstract TEXT,
    keywords TEXT,
    group_name TEXT DEFAULT '未分组',
    import_time TEXT,
    processing_status TEXT,
    error_message TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS paper_groups (
    group_name TEXT PRIMARY KEY,
    description TEXT,
    color TEXT DEFAULT '#fff39c',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sections (
    paper_id TEXT PRIMARY KEY,
    full_text_path TEXT,
    sections_json_path TEXT,
    abstract TEXT,
    introduction TEXT,
    methods TEXT,
    results TEXT,
    discussion TEXT,
    conclusion TEXT,
    references_text TEXT,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (paper_id) REFERENCES papers(paper_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS summaries (
    paper_id TEXT PRIMARY KEY,
    summary_json_path TEXT,
    prompt TEXT,
    raw_response TEXT,
    summary_json TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (paper_id) REFERENCES papers(paper_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS figures (
    figure_id TEXT PRIMARY KEY,
    paper_id TEXT,
    figure_label TEXT,
    page_number INTEGER,
    image_path TEXT,
    caption TEXT,
    llm_interpretation TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (paper_id) REFERENCES papers(paper_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS matrix (
    paper_id TEXT PRIMARY KEY,
    title TEXT,
    title_cn TEXT,
    first_author TEXT,
    year TEXT,
    journal TEXT,
    doi TEXT,
    group_name TEXT,
    research_field TEXT,
    research_question TEXT,
    principle TEXT,
    method_type TEXT,
    sample_type TEXT,
    data_type TEXT,
    model_system TEXT,
    key_methods TEXT,
    main_findings TEXT,
    innovation TEXT,
    borrowable_insights TEXT,
    limitations TEXT,
    future_directions TEXT,
    keywords_cn TEXT,
    reading_priority TEXT,
    relevance_score REAL,
    notes TEXT,
    tags TEXT,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (paper_id) REFERENCES papers(paper_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS processing_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id TEXT,
    step TEXT,
    status TEXT,
    message TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
