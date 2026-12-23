CREATE TABLE IF NOT EXISTS repos (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root_path TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending', -- pending | indexing | ready | failed
    error_message TEXT,
    file_count INTEGER NOT NULL DEFAULT 0,
    node_count INTEGER NOT NULL DEFAULT 0,
    edge_count INTEGER NOT NULL DEFAULT 0,
    languages_json TEXT NOT NULL DEFAULT '{}',
    parse_duration_ms INTEGER NOT NULL DEFAULT 0,
    indexed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,                    -- 稳定哈希：repo_id + level + qualified_name
    repo_id TEXT NOT NULL,
    level TEXT NOT NULL,                    -- L1_MODULE | L2_FILE | L3_SYMBOL
    kind TEXT NOT NULL,                     -- module | file | class | interface | enum | function | method | endpoint | table | cache
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    parent_id TEXT,                         -- 归属的上级模块或文件 ID
    file_path TEXT,                         -- 相对仓库根目录路径（统一正斜杠）
    language TEXT,                          -- java | python | typescript | javascript | vue | sql | redis
    start_line INTEGER,
    end_line INTEGER,
    loc INTEGER NOT NULL DEFAULT 0,
    is_test INTEGER NOT NULL DEFAULT 0,     -- 1 表示测试文件/测试方法
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS edges (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    level TEXT NOT NULL,                    -- L1_MODULE | L2_FILE | L3_SYMBOL
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    kind TEXT NOT NULL,                     -- IMPORTS | CALLS | CALLS_API | CALLS_RPC | INHERITS | IMPLEMENTS | READS | WRITES | AGGREGATES
    confidence TEXT NOT NULL DEFAULT 'exact', -- exact | inferred | heuristic
    weight INTEGER NOT NULL DEFAULT 1,      -- 聚合边权重（如模块间共有 14 次文件引用）
    evidence_file TEXT,                     -- 触发该依赖的源文件路径
    evidence_line INTEGER,                  -- 触发该依赖的精确行号
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_cache (
    cache_key TEXT PRIMARY KEY,             -- repo_id + node_id + content_sha256 + prompt_version
    repo_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- V0.2: Local application settings (LLM config, preferences, module aliases)
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- V0.2: Auto-generated & custom guided architecture tours
CREATE TABLE IF NOT EXISTS tours (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'auto',    -- auto | llm | custom
    steps_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);

-- V0.2: Architecture X-Ray audit findings
CREATE TABLE IF NOT EXISTS audit_findings (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    category TEXT NOT NULL,                 -- cycle | layer_violation | untested_write_api | fragile_hotspot | dangling_api
    severity TEXT NOT NULL,                 -- high | medium | low
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    node_ids_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_nodes_repo_level ON nodes(repo_id, level);
CREATE INDEX IF NOT EXISTS idx_nodes_repo_parent ON nodes(repo_id, parent_id);
CREATE INDEX IF NOT EXISTS idx_nodes_repo_name ON nodes(repo_id, name);
CREATE INDEX IF NOT EXISTS idx_nodes_repo_file ON nodes(repo_id, file_path);
CREATE INDEX IF NOT EXISTS idx_nodes_repo_kind ON nodes(repo_id, kind);
CREATE INDEX IF NOT EXISTS idx_edges_repo_level ON edges(repo_id, level);
CREATE INDEX IF NOT EXISTS idx_edges_source ON edges(repo_id, source_id);
CREATE INDEX IF NOT EXISTS idx_edges_target ON edges(repo_id, target_id);
CREATE INDEX IF NOT EXISTS idx_tours_repo ON tours(repo_id);
CREATE INDEX IF NOT EXISTS idx_audit_repo ON audit_findings(repo_id);

-- V1.0: Per-file SHA-256 hashes for incremental sync & Watch Mode
CREATE TABLE IF NOT EXISTS file_hashes (
    repo_id TEXT NOT NULL,
    file_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    mtime_ns INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (repo_id, file_path),
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);

-- V1.0: Multi-Repo Federated Workspaces (Cross-repo microservice stitching)
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    repo_ids_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- V1.0: Persisted Source Interview Drill Attempts & Weakness History
CREATE TABLE IF NOT EXISTS drill_attempts (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    symbol_name TEXT NOT NULL,
    round_level INTEGER NOT NULL,
    user_answer TEXT NOT NULL,
    overall_score INTEGER NOT NULL,
    passed INTEGER NOT NULL DEFAULT 0,
    architecture_score INTEGER NOT NULL DEFAULT 0,
    exception_score INTEGER NOT NULL DEFAULT 0,
    code_grounding_score INTEGER NOT NULL DEFAULT 0,
    feedback TEXT NOT NULL,
    missing_points_json TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL DEFAULT 'static_fallback',
    model TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);

-- V1.0: Custom User-Selected Drill Topics (on-demand grilling for ANY node)
CREATE TABLE IF NOT EXISTS custom_drill_topics (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    topic_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_drill_attempts_repo ON drill_attempts(repo_id, created_at);
CREATE INDEX IF NOT EXISTS idx_custom_drill_repo ON custom_drill_topics(repo_id);
