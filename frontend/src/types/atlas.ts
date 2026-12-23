export type ThemeMode = 'light' | 'dark';
export type ViewMode = 'import' | 'wiki' | 'graph' | 'evolution' | 'quality';
export type GraphLevel = 'L1' | 'L2' | 'L3';
export type GraphSubView = 'topology' | 'sequence' | 'lineage';
export type EvolutionWorkspaceTab = 'impact' | 'compare' | 'hotspots';
export type QualityWorkspaceTab = 'audit' | 'drill';
export type EdgeConfidence = 'exact' | 'inferred' | 'heuristic';
export type PersonaMode = 'beginner' | 'engineer';

export interface ConfidenceCounts {
  exact: number;
  inferred: number;
  heuristic: number;
}

export interface RepoSummary {
  id: string;
  name: string;
  root_path: string;
  status: 'pending' | 'indexing' | 'ready' | 'failed';
  error_message: string | null;
  file_count: number;
  node_count: number;
  edge_count: number;
  l1_count: number;
  l2_count: number;
  l3_count: number;
  languages: Record<string, number>;
  confidence_counts: ConfidenceCounts;
  parse_duration_ms: number;
  indexed_at: string | null;
  created_at: string;
}

export interface RepoStatus {
  repo_id: string;
  name: string;
  status: 'pending' | 'indexing' | 'ready' | 'failed';
  stage: string;
  progress: number;
  scanned_files: number;
  parsed_files: number;
  node_count: number;
  edge_count: number;
  duration_ms: number;
  languages: Record<string, number>;
  confidence_counts: ConfidenceCounts;
  error_message: string | null;
}

export interface AtlasNode {
  id: string;
  repo_id?: string;
  level: 'L1_MODULE' | 'L2_FILE' | 'L3_SYMBOL';
  kind: string;
  name: string;
  qualified_name: string;
  parent_id: string | null;
  file_path: string | null;
  language: string | null;
  start_line: number | null;
  end_line: number | null;
  loc: number;
  is_test: boolean;
  metadata: Record<string, unknown>;
}

export interface AtlasEdge {
  id: string;
  repo_id?: string;
  level: string;
  source_id: string;
  target_id: string;
  kind: string;
  confidence: EdgeConfidence;
  weight: number;
  evidence_file: string | null;
  evidence_line: number | null;
  is_highlight?: boolean;
}

export interface BreadcrumbItem {
  level: GraphLevel;
  id: string | null;
  label: string;
}

export interface GraphResponse {
  level: GraphLevel;
  focus_id: string | null;
  breadcrumbs: BreadcrumbItem[];
  nodes: AtlasNode[];
  edges: AtlasEdge[];
  stats: Record<string, number>;
}

export interface ImpactNodeItem {
  id: string;
  name: string;
  qualified_name: string;
  level: string;
  kind: string;
  language: string | null;
  file_path: string | null;
  start_line: number | null;
  end_line: number | null;
  hop: number;
  role: 'origin' | 'endpoint' | 'direct_caller' | 'indirect_caller' | 'test';
  is_test: boolean;
  module_name: string;
  route: string | null;
  http_method: string | null;
  loc: number;
  metadata: Record<string, unknown>;
}

export interface ImpactResponse {
  origin: ImpactNodeItem | null;
  depth?: number;
  include_heuristic?: boolean;
  impacted_nodes: ImpactNodeItem[];
  edges: AtlasEdge[];
  impacted_endpoints: ImpactNodeItem[];
  related_tests: ImpactNodeItem[];
  git?: {
    target: string;
    target_label: string;
    changed_files_total: number;
    added_lines: number;
    removed_lines: number;
    git_warning?: string | null;
  };
  changed_symbols?: ImpactNodeItem[];
  impacted_frontend?: ImpactNodeItem[];
  impacted_tables?: Array<{
    id: string;
    name: string;
    kind: string;
    language: string | null;
    file_path: string | null;
  }>;
  untested_warnings?: string[];
  summary: {
    changed_symbols_count?: number;
    affected_nodes: number;
    affected_files: number;
    affected_endpoints: number;
    affected_tables?: number;
    affected_modules: number;
    related_tests_count: number;
    risk_level: 'high' | 'medium' | 'low';
    suggested_commands: string[];
  };
}

export interface SourceLine {
  line: number;
  text: string;
}

export interface CodeCallLink {
  line: number;
  token: string;
  target_id: string;
  target_name: string;
  target_kind: string;
  target_file: string | null;
  target_start_line: number;
  edge_kind: string;
}

export interface SourceFileResponse {
  path: string;
  language: string;
  total_lines: number;
  window: [number, number];
  highlight: [number, number];
  content: string;
  lines: SourceLine[];
  has_comments: boolean;
  content_sha256: string;
  file_node: AtlasNode | null;
  symbols: AtlasNode[];
  call_links?: CodeCallLink[];
}

export interface VirtualAnnotation {
  line: number;
  text: string;
  kind: string;
}

export interface AnnotateResponse {
  path: string;
  source: 'llm' | 'ast_fallback';
  model?: string | null;
  persona?: PersonaMode;
  cached: boolean;
  annotations: VirtualAnnotation[];
}

export interface EvidenceCitation {
  path: string;
  start_line: number;
  end_line: number;
  label: string;
  verified: boolean;
  node_id?: string;
}

export interface ExplainState {
  loading: boolean;
  title: string;
  summary: string;
  source: 'llm' | 'static_fallback' | '';
  model?: string | null;
  cached: boolean;
  roleTags: string[];
  metrics: Record<string, unknown>;
  steps: string[];
  mermaid: string;
  evidence: EvidenceCitation[];
  rejectedCount: number;
  risks: string[];
  relatedTests: Array<{ id: string; name: string; file_path: string | null }>;
  error: string | null;
}

export interface LlmPreset {
  id: string;
  label: string;
  base_url: string;
  chat_model: string;
  fast_model: string;
}

export interface LlmSettingsPublic {
  configured: boolean;
  enabled: boolean;
  source: 'ui_saved' | 'env' | 'none';
  provider_preset: string;
  base_url: string;
  chat_model: string;
  fast_model: string;
  has_api_key: boolean;
  api_key_masked: string;
  cache_entries: number;
  presets: LlmPreset[];
}

export interface LlmTestResult {
  ok: boolean;
  latency_ms: number;
  model: string;
  reply?: string;
  error: string | null;
}

export interface ErrorBranch {
  kind: 'rollback' | 'rate_limit' | 'fallback' | 'catch' | 'throw' | string;
  label: string;
  line: number;
  snippet: string;
  file_path: string;
}

export interface TourStep {
  step: number;
  node_id: string;
  name: string;
  kind: string;
  language: string | null;
  title: string;
  narrative_beginner: string;
  narrative_engineer: string;
  file_path: string | null;
  start_line: number;
  end_line: number;
  edge_from_prev: string | null;
  error_branches?: ErrorBranch[];
}

export interface TourItem {
  id: string;
  repo_id: string;
  title: string;
  description: string;
  source: 'auto' | 'llm' | 'custom';
  steps: TourStep[];
  created_at: string;
}

export interface AskSequenceStep {
  step: number;
  node_id?: string;
  actor: string;
  action: string;
  file_path?: string | null;
  line?: number;
}

export interface AskTurn {
  question: string;
  answer: string;
  source: 'llm' | 'static_fallback' | '';
  model?: string | null;
  sequence: AskSequenceStep[];
  evidence: EvidenceCitation[];
}

export interface AskState {
  active: boolean;
  loading: boolean;
  question: string;
  answer: string;
  source: 'llm' | 'static_fallback' | '';
  model?: string | null;
  nodes: AtlasNode[];
  edges: AtlasEdge[];
  sequence: AskSequenceStep[];
  evidence: EvidenceCitation[];
  rejectedCount: number;
  turns: AskTurn[];
  error: string | null;
}

export type AuditCategory =
  | 'cycle'
  | 'layer_violation'
  | 'untested_write_api'
  | 'fragile_hotspot'
  | 'dangling_api';

export interface AuditFinding {
  id: string;
  repo_id: string;
  category: AuditCategory;
  severity: 'high' | 'medium' | 'low';
  title: string;
  summary: string;
  node_ids: string[];
  evidence: Array<{
    path: string;
    start_line: number;
    end_line: number;
    label: string;
  }>;
  created_at: string;
}

export interface AuditResponse {
  repo_id: string;
  repo_name: string;
  health_score: number;
  total_findings: number;
  severity_counts: { high: number; medium: number; low: number };
  category_counts: Record<AuditCategory, number>;
  findings: AuditFinding[];
}

export interface AuditFindingSubgraph {
  finding: AuditFinding;
  nodes: AtlasNode[];
  edges: AtlasEdge[];
}

export interface AuditFixPromptResponse {
  finding_id: string;
  filename: string;
  content: string;
  char_count: number;
  estimated_tokens: number;
}

export interface ExportContextResponse {
  format: 'agent_md' | 'architecture_md' | 'mermaid';
  filename: string;
  content: string;
  char_count: number;
  estimated_tokens: number;
}

// V0.3 Data Lineage
export interface DataAssetSummary {
  id: string;
  name: string;
  kind: 'table' | 'cache';
  language: string | null;
  file_path: string | null;
  writers_count: number;
  readers_count: number;
  total_touchpoints: number;
}

export interface DataTablesResponse {
  repo_id: string;
  total: number;
  tables_count: number;
  caches_count: number;
  assets: DataAssetSummary[];
}

export interface DataLineageResponse {
  center: AtlasNode | null;
  nodes: AtlasNode[];
  edges: AtlasEdge[];
  writers: AtlasNode[];
  readers: AtlasNode[];
  upstream_endpoints: AtlasNode[];
}

// V0.3 Living Architecture Wiki
export interface WikiSubsystem {
  id: string;
  name: string;
  language: string;
  file_count: number;
  endpoint_count: number;
  loc: number;
  in_degree: number;
  out_degree: number;
  summary: string;
  key_files: EvidenceCitation[];
}

export interface WikiMechanism {
  id: string;
  title: string;
  description: string;
  hit_count: number;
  citations: EvidenceCitation[];
}

export interface WikiMustReadFile {
  rank: number;
  node_id: string;
  name: string;
  path: string;
  module: string;
  language: string;
  role: string;
  loc: number;
  in_degree: number;
  out_degree: number;
}

export interface WikiResponse {
  repo_id: string;
  repo_name: string;
  root_path: string;
  source: 'llm' | 'static';
  model: string | null;
  cached?: boolean;
  overview: string;
  tech_stack: string[];
  stats: {
    files: number;
    modules: number;
    symbols: number;
    endpoints: number;
    tables: number;
    caches: number;
    calls_api: number;
    calls_rpc: number;
    health_score: number;
  };
  subsystems: WikiSubsystem[];
  top_tables: DataAssetSummary[];
  mechanisms: WikiMechanism[];
  must_read_files: WikiMustReadFile[];
  recommended_tours: Array<{
    id: string;
    title: string;
    description: string;
    steps_count: number;
  }>;
}

// V0.3 Source-Anchored 4-Level Interview Drill
export interface DrillRound {
  level: number;
  stage: string;
  title: string;
  anchor_file: string;
  anchor_start: number;
  anchor_end: number;
  question: string;
  reference_points: string;
  rubric_keywords: string[];
}

export interface DrillTopic {
  id: string;
  node_id: string;
  title: string;
  symbol_name: string;
  qualified_name: string;
  file_path: string;
  start_line: number;
  end_line: number;
  rounds: DrillRound[];
}

export interface DrillTopicsResponse {
  repo_id: string;
  topics: DrillTopic[];
  total: number;
}

export interface DrillEvaluation {
  source: 'llm' | 'static_fallback';
  model: string | null;
  passed: boolean;
  overall_score: number;
  dimensions: {
    architecture: number;
    exception_handling: number;
    code_grounding: number;
  };
  feedback: string;
  missing_points: string[];
  reference_points: string;
  follow_up_hint: string;
}

// V0.4 Git Commit Comparison (Architecture Diff), PR Gate & Evolution Hotspots
export interface GitCommitItem {
  hash: string;
  short_hash: string;
  date: string;
  author: string;
  subject: string;
  refs: string;
  files_changed: number;
  insertions: number;
  deletions: number;
  is_working_tree: boolean;
}

export interface GitCommitsResponse {
  repo_id: string;
  repo_name: string;
  branch: string;
  has_working_tree_changes: boolean;
  working_tree_changed_count: number;
  default_base: string;
  default_head: string;
  commits: GitCommitItem[];
  total: number;
}

export interface GitDiffGateCheck {
  id: string;
  title: string;
  status: 'pass' | 'warn' | 'block';
  detail: string;
}

export interface GitDiffFileSummary {
  path: string;
  name: string;
  status: 'added' | 'modified' | 'removed';
  language: string;
  is_test: boolean;
  is_code: boolean;
  module: string;
  fan_in: number;
  insertions: number;
  deletions: number;
  symbols_added: number;
  symbols_removed: number;
  symbols_modified: number;
}

export interface GitSymbolDiff {
  id: string;
  name: string;
  qualified_name: string;
  kind: string;
  file_path: string;
  status: 'added' | 'modified' | 'removed';
  base_loc: number;
  head_loc: number;
  start_line: number;
  route?: string | null;
  http_method?: string | null;
  breaking?: boolean;
  signature_changed?: boolean;
}

export interface GitDiffNode {
  id: string;
  name: string;
  qualified_name: string;
  file_path: string | null;
  kind: string;
  language: string;
  module: string;
  status: 'added' | 'modified' | 'removed' | 'unchanged';
  fan_in: number;
  insertions: number;
  deletions: number;
  is_changed_file: boolean;
}

export interface GitDiffEdge {
  id: string;
  source_id: string;
  target_id: string;
  source_name: string;
  target_name: string;
  kind: string;
  status: 'added' | 'removed' | 'unchanged';
  evidence_file: string;
  evidence_line: number;
}

export interface GitCompareResponse {
  repo_id: string;
  repo_name: string;
  base: { ref: string; short_hash: string; date: string; author: string; subject: string };
  head: { ref: string; short_hash: string; date: string; author: string; subject: string };
  gate: {
    verdict: 'PASS' | 'WARN' | 'BLOCK';
    checks: GitDiffGateCheck[];
  };
  summary: {
    total_files_changed: number;
    code_files_changed: number;
    test_files_changed: number;
    insertions: number;
    deletions: number;
    symbols_added: number;
    symbols_modified: number;
    symbols_removed: number;
    edges_added: number;
    edges_removed: number;
    api_changes: number;
    table_changes: number;
  };
  changed_files: GitDiffFileSummary[];
  symbol_diffs: GitSymbolDiff[];
  api_diffs: GitSymbolDiff[];
  table_diffs: Array<{
    table: string;
    operation: string;
    status: string;
    file_path: string;
    line: number;
  }>;
  edge_diffs: GitDiffEdge[];
  diff_graph: {
    nodes: GitDiffNode[];
    edges: GitDiffEdge[];
  };
}

export interface GitFileDiffLine {
  type: 'hunk' | 'add' | 'del' | 'ctx';
  old_line: number | null;
  new_line: number | null;
  text: string;
}

export interface GitFileDiffResponse {
  path: string;
  base_ref: string;
  head_ref: string;
  language: string;
  lines: GitFileDiffLine[];
  additions: number;
  deletions: number;
}

export interface GitHotspotItem {
  node_id: string;
  name: string;
  file_path: string;
  module: string;
  language: string;
  churn_commits: number;
  lines_added: number;
  lines_deleted: number;
  authors_count: number;
  last_modified: string;
  fan_in: number;
  fan_out: number;
  loc: number;
  hotspot_score: number;
  quadrant: 'critical_hotspot' | 'active_feature' | 'stable_core' | 'quiet';
}

export interface GitHotspotsResponse {
  repo_id: string;
  repo_name: string;
  window_label: string;
  commits_scanned: number;
  thresholds: { churn: number; fan_in: number };
  quadrant_counts: {
    critical_hotspot: number;
    active_feature: number;
    stable_core: number;
    quiet: number;
  };
  items: GitHotspotItem[];
}

// V1.0 Column / State-Machine Lineage
export interface StateFieldTouchpoint {
  node_id: string;
  file_path: string;
  file_name: string;
  language: string;
  line: number;
  value: string;
  snippet: string;
}

export interface StateFieldSummary {
  field: string;
  writers_count: number;
  readers_count: number;
  states: string[];
  writers: StateFieldTouchpoint[];
  readers: StateFieldTouchpoint[];
}

export interface StateFieldsResponse {
  repo_id: string;
  total: number;
  fields: StateFieldSummary[];
}

export interface StateMachineResponse {
  field: string | null;
  states: string[];
  nodes: AtlasNode[];
  edges: AtlasEdge[];
  writers: StateFieldTouchpoint[];
  readers: StateFieldTouchpoint[];
}

// V1.0 Incremental Sync & Watch Mode
export interface IncrementalSyncResponse {
  repo_id: string;
  changed: boolean;
  baseline_seeded?: boolean;
  added: string[];
  modified: string[];
  deleted: string[];
  node_count?: number;
  edge_count?: number;
  duration_ms: number;
  revision: number;
}

export interface WatchStatusResponse {
  repo_id: string;
  active: boolean;
  revision: number;
  last_checked_at: string | null;
  last_synced_at: string | null;
  last_diff_summary: { added: number; modified: number; deleted: number };
}

// V1.0 Persisted Drill History & STAR Script
export interface DrillHistoryResponse {
  repo_id: string;
  total_attempts: number;
  passed_rounds: number;
  mastery: {
    architecture: number;
    exception_handling: number;
    code_grounding: number;
  };
  latest_evaluations: Record<string, DrillEvaluation>;
  weaknesses: Array<{
    symbol_name: string;
    round_level: number;
    overall_score: number;
    missing_points: string[];
    created_at: string;
  }>;
  recent_attempts: Array<{
    id: string;
    topic_id: string;
    symbol_name: string;
    round_level: number;
    overall_score: number;
    passed: boolean;
    created_at: string;
  }>;
}

export interface StarScriptResponse {
  topic_id: string;
  title: string;
  source: 'llm' | 'static_fallback';
  model: string | null;
  markdown: string;
  resume_bullets: string[];
}

export interface HtmlReportResponse {
  repo_id: string;
  filename: string;
  html: string;
  byte_size: number;
}

// V1.0 Multi-Repo Federated Workspaces
export interface FederatedWorkspace {
  id: string;
  name: string;
  description: string;
  repo_ids: string[];
  repos: RepoSummary[];
  created_at: string;
  updated_at: string;
}

export interface FederatedGraphResponse {
  workspace: FederatedWorkspace;
  nodes: Array<{
    id: string;
    repo_id: string | null;
    kind: 'repo' | 'shared_table';
    name: string;
    subtitle: string;
    languages: string[];
  }>;
  edges: Array<{
    id: string;
    source_id: string;
    target_id: string;
    kind: 'SHARED_TABLE' | 'CROSS_REPO_HTTP' | 'CROSS_REPO_RPC';
    label: string;
  }>;
  contracts: Array<{
    kind: 'SHARED_TABLE' | 'CROSS_REPO_HTTP' | 'CROSS_REPO_RPC';
    title: string;
    repos: string[];
    detail: string;
  }>;
  stats: {
    repos_count: number;
    shared_tables: number;
    cross_http: number;
    cross_rpc: number;
  };
}
