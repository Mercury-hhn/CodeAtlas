import type {
  AnnotateResponse,
  AskSequenceStep,
  AtlasEdge,
  AtlasNode,
  AuditFindingSubgraph,
  AuditFixPromptResponse,
  AuditResponse,
  DataLineageResponse,
  DataTablesResponse,
  DrillEvaluation,
  DrillHistoryResponse,
  DrillTopic,
  DrillTopicsResponse,
  EvidenceCitation,
  ExportContextResponse,
  FederatedGraphResponse,
  FederatedWorkspace,
  GitCommitsResponse,
  GitCompareResponse,
  GitFileDiffResponse,
  GitHotspotsResponse,
  GraphLevel,
  GraphResponse,
  HtmlReportResponse,
  ImpactResponse,
  IncrementalSyncResponse,
  LlmSettingsPublic,
  LlmTestResult,
  PersonaMode,
  RepoStatus,
  RepoSummary,
  SourceFileResponse,
  StarScriptResponse,
  StateFieldsResponse,
  StateMachineResponse,
  TourItem,
  WatchStatusResponse,
  WikiResponse,
} from '../types/atlas';

import { getApiBase, getAuthToken } from '../desktop/bridge';

function buildHeaders(extra?: HeadersInit): Record<string, string> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  if (extra) {
    if (extra instanceof Headers) {
      extra.forEach((value, key) => {
        headers[key] = value;
      });
    } else if (Array.isArray(extra)) {
      for (const [key, value] of extra) {
        headers[key] = value;
      }
    } else {
      Object.assign(headers, extra);
    }
  }
  const token = getAuthToken();
  if (token) {
    headers['X-CodeAtlas-Token'] = token;
  }
  return headers;
}

function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${getApiBase()}${path}`, {
    ...init,
    headers: buildHeaders(init?.headers),
  });
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      if (errBody?.detail) detail = String(errBody.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

async function consumeSse(
  res: Response,
  onEvent: (eventName: string, payload: unknown) => void,
): Promise<void> {
  if (!res.body) return;
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const flush = (rawBlock: string) => {
    let evName = 'message';
    const dataLines: string[] = [];
    for (const line of rawBlock.split(/\r?\n/)) {
      if (line.startsWith('event:')) evName = line.slice(6).trim();
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
    }
    if (!dataLines.length) return;
    onEvent(evName, JSON.parse(dataLines.join('\n')));
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || '';
    for (const block of blocks) {
      if (block.trim()) flush(block);
    }
  }
  if (buffer.trim()) flush(buffer);
}

export const atlasApi = {
  health(): Promise<{
    status: string;
    version?: string;
    engine: string;
    llm_configured: boolean;
    llm_model?: string | null;
  }> {
    return requestJson('/api/health');
  },

  // LLM Settings
  getLlmSettings(): Promise<LlmSettingsPublic> {
    return requestJson('/api/settings/llm');
  },

  updateLlmSettings(body: {
    provider_preset: string;
    base_url: string;
    api_key?: string;
    clear_api_key?: boolean;
    chat_model: string;
    fast_model?: string;
    enabled?: boolean;
  }): Promise<LlmSettingsPublic> {
    return requestJson('/api/settings/llm', {
      method: 'PUT',
      body: JSON.stringify(body),
    });
  },

  testLlmSettings(body: {
    provider_preset?: string;
    base_url?: string;
    api_key?: string;
    chat_model?: string;
  }): Promise<LlmTestResult> {
    return requestJson('/api/settings/llm/test', {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },

  clearAiCache(repoId?: string): Promise<{ cleared: number }> {
    const qs = repoId ? `?repo_id=${encodeURIComponent(repoId)}` : '';
    return requestJson(`/api/settings/cache${qs}`, { method: 'DELETE' });
  },

  // Repositories
  listRepos(): Promise<{ repos: RepoSummary[]; total: number }> {
    return requestJson('/api/repos');
  },

  indexRepo(
    rootPath: string,
    name?: string,
  ): Promise<{ repo_id: string; name: string; root_path: string; status: string }> {
    return requestJson('/api/repos/index', {
      method: 'POST',
      body: JSON.stringify({
        root_path: rootPath,
        name: name?.trim() || undefined,
      }),
    });
  },

  deleteRepo(repoId: string): Promise<{ deleted: boolean; repo_id: string }> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}`, { method: 'DELETE' });
  },

  getStatus(repoId: string): Promise<RepoStatus> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/status`);
  },

  // Graph & Impact
  getGraph(
    repoId: string,
    params: {
      level: GraphLevel;
      focusId?: string | null;
      depth?: number;
      includeHeuristic?: boolean;
      includeTests?: boolean;
    },
  ): Promise<GraphResponse> {
    const qs = new URLSearchParams();
    qs.set('level', params.level);
    if (params.focusId) qs.set('focus_id', params.focusId);
    if (params.depth) qs.set('depth', String(params.depth));
    qs.set('include_heuristic', String(Boolean(params.includeHeuristic)));
    qs.set('include_tests', String(Boolean(params.includeTests)));
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/graph?${qs.toString()}`);
  },

  getImpact(
    repoId: string,
    nodeId: string,
    depth = 3,
    includeHeuristic = false,
  ): Promise<ImpactResponse> {
    const qs = new URLSearchParams({
      node_id: nodeId,
      depth: String(depth),
      include_heuristic: String(includeHeuristic),
    });
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/impact?${qs.toString()}`);
  },

  getGitImpact(
    repoId: string,
    target: 'working_tree' | 'staged' | 'head_prev' = 'working_tree',
    depth = 3,
    includeHeuristic = false,
  ): Promise<ImpactResponse> {
    const qs = new URLSearchParams({
      target,
      depth: String(depth),
      include_heuristic: String(includeHeuristic),
    });
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/impact/git?${qs.toString()}`);
  },

  // Source & Search
  getFile(
    repoId: string,
    path: string,
    startLine?: number | null,
    endLine?: number | null,
  ): Promise<SourceFileResponse> {
    const qs = new URLSearchParams({ path });
    if (startLine && startLine >= 1) qs.set('start_line', String(startLine));
    if (endLine && endLine >= 1) qs.set('end_line', String(endLine));
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/file?${qs.toString()}`);
  },

  search(repoId: string, q: string, limit = 30): Promise<{ query: string; items: AtlasNode[]; total: number }> {
    const qs = new URLSearchParams({ q, limit: String(limit) });
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/search?${qs.toString()}`);
  },

  annotate(
    repoId: string,
    body: {
      path: string;
      start_line?: number;
      end_line?: number;
      node_id?: string | null;
      persona?: PersonaMode;
      force_refresh?: boolean;
    },
  ): Promise<AnnotateResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/annotate`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },

  async streamExplain(
    repoId: string,
    nodeId: string,
    options: { persona?: PersonaMode; forceRefresh?: boolean },
    callbacks: {
      onSummary?: (data: {
        title: string;
        summary: string;
        source: 'llm' | 'static_fallback';
        model?: string | null;
        role_tags: string[];
        metrics: Record<string, unknown>;
      }) => void;
      onDataflow?: (data: { steps: string[]; mermaid: string }) => void;
      onEvidence?: (data: { items: EvidenceCitation[]; rejected_count: number }) => void;
      onRisks?: (data: { items: string[]; related_tests: Array<{ id: string; name: string; file_path: string | null }> }) => void;
      onDone?: (data: { cached: boolean; source: 'llm' | 'static_fallback'; model?: string | null }) => void;
    },
    signal?: AbortSignal,
  ): Promise<void> {
    const res = await apiFetch(`/api/repos/${encodeURIComponent(repoId)}/explain`, {
      method: 'POST',
      body: JSON.stringify({
        node_id: nodeId,
        mode: 'architecture',
        persona: options.persona || 'engineer',
        force_refresh: Boolean(options.forceRefresh),
      }),
      signal,
    });
    if (!res.ok) throw new Error(`Explain failed (HTTP ${res.status})`);
    await consumeSse(res, (evName, parsed) => {
      const p = parsed as never;
      if (evName === 'summary') callbacks.onSummary?.(p);
      else if (evName === 'dataflow') callbacks.onDataflow?.(p);
      else if (evName === 'evidence') callbacks.onEvidence?.(p);
      else if (evName === 'risks') callbacks.onRisks?.(p);
      else if (evName === 'done') callbacks.onDone?.(p);
    });
  },

  // Guided Tours & Multi-Turn Ask GPS
  getTours(repoId: string, refresh = false): Promise<{ repo_id: string; tours: TourItem[]; total: number }> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/tours?refresh=${String(refresh)}`);
  },

  async streamAsk(
    repoId: string,
    question: string,
    persona: PersonaMode,
    callbacks: {
      onSubgraph?: (data: { nodes: AtlasNode[]; edges: AtlasEdge[]; matched_tokens: string[] }) => void;
      onAnswer?: (data: {
        question: string;
        persona: PersonaMode;
        source: 'llm' | 'static_fallback';
        model?: string | null;
        answer: string;
      }) => void;
      onSequence?: (data: { steps: AskSequenceStep[] }) => void;
      onEvidence?: (data: { items: EvidenceCitation[]; rejected_count: number }) => void;
      onDone?: (data: { source: 'llm' | 'static_fallback'; model?: string | null; node_count: number }) => void;
    },
    signal?: AbortSignal,
    options?: {
      history?: Array<{ role: 'user' | 'assistant'; content: string }>;
      pinnedNodeIds?: string[];
    },
  ): Promise<void> {
    const res = await apiFetch(`/api/repos/${encodeURIComponent(repoId)}/ask`, {
      method: 'POST',
      body: JSON.stringify({
        question,
        persona,
        history: options?.history || [],
        pinned_node_ids: options?.pinnedNodeIds || [],
      }),
      signal,
    });
    if (!res.ok) throw new Error(`Ask failed (HTTP ${res.status})`);
    await consumeSse(res, (evName, parsed) => {
      const p = parsed as never;
      if (evName === 'subgraph') callbacks.onSubgraph?.(p);
      else if (evName === 'answer') callbacks.onAnswer?.(p);
      else if (evName === 'sequence') callbacks.onSequence?.(p);
      else if (evName === 'evidence') callbacks.onEvidence?.(p);
      else if (evName === 'done') callbacks.onDone?.(p);
    });
  },

  // V0.3 Data Lineage
  listDataTables(repoId: string): Promise<DataTablesResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/data/tables`);
  },

  getDataLineage(repoId: string, tableId?: string | null): Promise<DataLineageResponse> {
    const qs = tableId ? `?table_id=${encodeURIComponent(tableId)}` : '';
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/data/lineage${qs}`);
  },

  // V0.3 Living Architecture Wiki
  getWiki(repoId: string, refresh = false): Promise<WikiResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/wiki?refresh=${String(refresh)}`);
  },

  // V0.3 Source Interview Drill
  listDrillTopics(repoId: string): Promise<DrillTopicsResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/drill/topics`);
  },

  evaluateDrillAnswer(
    repoId: string,
    body: { topic_id: string; round_level: number; user_answer: string },
  ): Promise<DrillEvaluation> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/drill/evaluate`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },

  // Architecture X-Ray Audit + Visual Red-Cycle + Codex Fix Prompt
  getAudit(repoId: string, refresh = false): Promise<AuditResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/audit?refresh=${String(refresh)}`);
  },

  getAuditFindingGraph(repoId: string, findingId: string): Promise<AuditFindingSubgraph> {
    return requestJson(
      `/api/repos/${encodeURIComponent(repoId)}/audit/${encodeURIComponent(findingId)}/graph`,
    );
  },

  getAuditFixPrompt(repoId: string, findingId: string): Promise<AuditFixPromptResponse> {
    return requestJson(
      `/api/repos/${encodeURIComponent(repoId)}/audit/${encodeURIComponent(findingId)}/fix-prompt`,
      { method: 'POST' },
    );
  },

  // V0.4 Git Commit Comparison (Architecture Diff) & Evolution Hotspots
  listGitCommits(repoId: string, limit = 40): Promise<GitCommitsResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/git/commits?limit=${limit}`);
  },

  compareGitCommits(repoId: string, base: string, head = 'HEAD'): Promise<GitCompareResponse> {
    const qs = new URLSearchParams({ base, head });
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/git/compare?${qs.toString()}`);
  },

  getGitCompareFileDiff(
    repoId: string,
    base: string,
    head: string,
    path: string,
  ): Promise<GitFileDiffResponse> {
    const qs = new URLSearchParams({ base, head, path });
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/git/compare/file?${qs.toString()}`);
  },

  getGitHotspots(repoId: string, days = 180): Promise<GitHotspotsResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/git/hotspots?days=${days}`);
  },

  // V1.0 State Machines, Incremental Sync/Watch, Custom Drill & STAR, HTML Report, Multi-Repo Federation
  listStateFields(repoId: string): Promise<StateFieldsResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/data/states`);
  },

  getStateMachine(repoId: string, field?: string | null): Promise<StateMachineResponse> {
    const qs = field ? `?field=${encodeURIComponent(field)}` : '';
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/data/state-machine${qs}`);
  },

  syncRepoIncremental(repoId: string): Promise<IncrementalSyncResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/sync`, { method: 'POST' });
  },

  startWatch(repoId: string): Promise<WatchStatusResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/watch/start`, { method: 'POST' });
  },

  stopWatch(repoId: string): Promise<WatchStatusResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/watch/stop`, { method: 'POST' });
  },

  getWatchStatus(repoId: string): Promise<WatchStatusResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/watch/status`);
  },

  createCustomDrill(repoId: string, nodeId: string): Promise<DrillTopic> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/drill/custom`, {
      method: 'POST',
      body: JSON.stringify({ node_id: nodeId }),
    });
  },

  getDrillHistory(repoId: string): Promise<DrillHistoryResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/drill/history`);
  },

  generateStarScript(repoId: string, topicId?: string | null): Promise<StarScriptResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/drill/star-script`, {
      method: 'POST',
      body: JSON.stringify({ topic_id: topicId || null }),
    });
  },

  getHtmlReport(repoId: string): Promise<HtmlReportResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/export/html-report`);
  },

  listWorkspaces(): Promise<{ workspaces: FederatedWorkspace[]; total: number }> {
    return requestJson('/api/workspaces');
  },

  createWorkspace(body: {
    name: string;
    repo_ids: string[];
    description?: string;
  }): Promise<FederatedGraphResponse> {
    return requestJson('/api/workspaces', {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },

  getWorkspaceGraph(workspaceId: string): Promise<FederatedGraphResponse> {
    return requestJson(`/api/workspaces/${encodeURIComponent(workspaceId)}/graph`);
  },

  deleteWorkspace(workspaceId: string): Promise<{ deleted: boolean; workspace_id: string }> {
    return requestJson(`/api/workspaces/${encodeURIComponent(workspaceId)}`, { method: 'DELETE' });
  },

  exportContext(
    repoId: string,
    body: {
      mode: 'subgraph' | 'impact' | 'git_diff' | 'tour' | 'audit';
      node_ids?: string[];
      format: 'agent_md' | 'architecture_md' | 'mermaid';
      title?: string;
      git_target?: string;
    },
  ): Promise<ExportContextResponse> {
    return requestJson(`/api/repos/${encodeURIComponent(repoId)}/export/context`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },
};
