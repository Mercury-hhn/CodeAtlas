import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import {
  Database,
  Flame,
  GitCommitHorizontal,
  GitCompareArrows,
  GraduationCap,
  Loader2,
  Network,
  Radar,
  ShieldAlert,
} from 'lucide-react';
import { atlasApi } from './api/client';
import { ExportContextModal } from './components/ExportContextModal';
import type { ImpactMode } from './components/ImpactSandboxView';
import { LlmSettingsModal } from './components/LlmSettingsModal';
import { McpConfigModal } from './components/McpConfigModal';
import { RepoImportView } from './components/RepoImportView';
import { SidebarTree } from './components/SidebarTree';
import { TopBar } from './components/TopBar';
import { type DesktopToastPayload, isTauriDesktop, saveHtmlReportNative } from './desktop/bridge';
import type {
  AnnotateResponse,
  AskState,
  AtlasEdge,
  AtlasNode,
  AuditFinding,
  AuditFindingSubgraph,
  AuditFixPromptResponse,
  AuditResponse,
  BreadcrumbItem,
  CodeCallLink,
  DataAssetSummary,
  DataLineageResponse,
  DrillEvaluation,
  DrillHistoryResponse,
  DrillTopic,
  EvidenceCitation,
  EvolutionWorkspaceTab,
  ExplainState,
  FederatedGraphResponse,
  FederatedWorkspace,
  GitCommitsResponse,
  GitCompareResponse,
  GitFileDiffResponse,
  GitHotspotItem,
  GitHotspotsResponse,
  GraphLevel,
  GraphResponse,
  GraphSubView,
  ImpactNodeItem,
  ImpactResponse,
  PersonaMode,
  QualityWorkspaceTab,
  RepoStatus,
  RepoSummary,
  SourceFileResponse,
  StarScriptResponse,
  StateFieldSummary,
  StateMachineResponse,
  ThemeMode,
  TourItem,
  ViewMode,
  WatchStatusResponse,
  WikiResponse,
} from './types/atlas';

// V1.0 Lazy-loaded heavy workspace views -> cuts main bundle by >50%
const ArchitectureWikiView = lazy(() =>
  import('./components/ArchitectureWikiView').then((m) => ({ default: m.ArchitectureWikiView })),
);
const GraphCanvas = lazy(() =>
  import('./components/GraphCanvas').then((m) => ({ default: m.GraphCanvas })),
);
const InspectorPanel = lazy(() =>
  import('./components/InspectorPanel').then((m) => ({ default: m.InspectorPanel })),
);
const DataLineageView = lazy(() =>
  import('./components/DataLineageView').then((m) => ({ default: m.DataLineageView })),
);
const ImpactSandboxView = lazy(() =>
  import('./components/ImpactSandboxView').then((m) => ({ default: m.ImpactSandboxView })),
);
const GitEvolutionView = lazy(() =>
  import('./components/GitEvolutionView').then((m) => ({ default: m.GitEvolutionView })),
);
const XRayAuditView = lazy(() =>
  import('./components/XRayAuditView').then((m) => ({ default: m.XRayAuditView })),
);
const InterviewDrillView = lazy(() =>
  import('./components/InterviewDrillView').then((m) => ({ default: m.InterviewDrillView })),
);
const CommandPaletteModal = lazy(() =>
  import('./components/CommandPaletteModal').then((m) => ({ default: m.CommandPaletteModal })),
);

const EMPTY_EXPLAIN: ExplainState = {
  loading: false,
  title: '',
  summary: '',
  source: '',
  model: null,
  cached: false,
  roleTags: [],
  metrics: {},
  steps: [],
  mermaid: '',
  evidence: [],
  rejectedCount: 0,
  risks: [],
  relatedTests: [],
  error: null,
};

const EMPTY_ASK: AskState = {
  active: false,
  loading: false,
  question: '',
  answer: '',
  source: '',
  model: null,
  nodes: [],
  edges: [],
  sequence: [],
  evidence: [],
  rejectedCount: 0,
  turns: [],
  error: null,
};

function WorkspaceLoader() {
  return (
    <div className="studio-dot-grid flex flex-1 items-center justify-center gap-2 text-[12.5px]" style={{ color: 'var(--text-2)' }}>
      <Loader2 size={15} className="animate-spin" style={{ color: 'var(--accent)' }} />
      正在加载工作台模块...
    </div>
  );
}

export function App() {
  const [theme, setTheme] = useState<ThemeMode>('light');
  const [activeView, setActiveView] = useState<ViewMode>('import');
  const [evolutionTab, setEvolutionTab] = useState<EvolutionWorkspaceTab>('compare');
  const [qualityTab, setQualityTab] = useState<QualityWorkspaceTab>('audit');
  const [persona, setPersona] = useState<PersonaMode>('beginner');
  const [engineOnline, setEngineOnline] = useState(true);
  const [llmConfigured, setLlmConfigured] = useState(false);
  const [llmModel, setLlmModel] = useState<string | null>(null);
  const [settingsModalOpen, setSettingsModalOpen] = useState(false);
  const [mcpModalOpen, setMcpModalOpen] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  // Repositories, Multi-Repo Federation & Watch Mode
  const [repos, setRepos] = useState<RepoSummary[]>([]);
  const [activeRepo, setActiveRepo] = useState<RepoSummary | null>(null);
  const [indexingStatus, setIndexingStatus] = useState<RepoStatus | null>(null);
  const [indexingError, setIndexingError] = useState<string | null>(null);
  const pollTimerRef = useRef<number | null>(null);
  const [watchStatus, setWatchStatus] = useState<WatchStatusResponse | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [exportingHtml, setExportingHtml] = useState(false);
  const [workspaces, setWorkspaces] = useState<FederatedWorkspace[]>([]);
  const [activeFederation, setActiveFederation] = useState<FederatedGraphResponse | null>(null);
  const [federationLoading, setFederationLoading] = useState(false);

  // Graph State
  const [l1Modules, setL1Modules] = useState<AtlasNode[]>([]);
  const [graphData, setGraphData] = useState<GraphResponse | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [level, setLevel] = useState<GraphLevel>('L1');
  const [graphSubView, setGraphSubView] = useState<GraphSubView>('topology');
  const [focusId, setFocusId] = useState<string | null>(null);
  const [activeModuleId, setActiveModuleId] = useState<string | null>(null);
  const [l3Depth, setL3Depth] = useState(2);
  const [includeHeuristic, setIncludeHeuristic] = useState(false);
  const [includeTests, setIncludeTests] = useState(false);
  const [selectedNode, setSelectedNode] = useState<AtlasNode | null>(null);

  // Guided Tours
  const [tours, setTours] = useState<TourItem[]>([]);
  const [toursLoading, setToursLoading] = useState(false);
  const [activeTour, setActiveTour] = useState<TourItem | null>(null);
  const [tourStepIdx, setTourStepIdx] = useState(0);
  const [tourNodes, setTourNodes] = useState<AtlasNode[]>([]);
  const [tourEdges, setTourEdges] = useState<AtlasEdge[]>([]);

  // Multi-Turn Ask-the-Atlas GPS
  const [askState, setAskState] = useState<AskState>(EMPTY_ASK);
  const askAbortRef = useRef<AbortController | null>(null);

  // Source Code & AI Virtual Annotations
  const [source, setSource] = useState<SourceFileResponse | null>(null);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [sourceError, setSourceError] = useState<string | null>(null);
  const [annotationsEnabled, setAnnotationsEnabled] = useState(false);
  const [annotationsLoading, setAnnotationsLoading] = useState(false);
  const [annotationData, setAnnotationData] = useState<AnnotateResponse | null>(null);

  // Explain SSE
  const [explain, setExplain] = useState<ExplainState>(EMPTY_EXPLAIN);
  const explainAbortRef = useRef<AbortController | null>(null);

  // Impact Sandbox
  const [impactMode, setImpactMode] = useState<ImpactMode>('single');
  const [impactData, setImpactData] = useState<ImpactResponse | null>(null);
  const [impactError, setImpactError] = useState<string | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);
  const [impactTargetId, setImpactTargetId] = useState<string | null>(null);
  const [impactDepth, setImpactDepth] = useState(3);
  const [impactIncludeHeuristic, setImpactIncludeHeuristic] = useState(false);
  const [selectedImpactId, setSelectedImpactId] = useState<string | null>(null);

  // Data Lineage + State-Machine Lineage
  const [dataAssets, setDataAssets] = useState<DataAssetSummary[]>([]);
  const [dataAssetsLoading, setDataAssetsLoading] = useState(false);
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);
  const [lineageData, setLineageData] = useState<DataLineageResponse | null>(null);
  const [lineageLoading, setLineageLoading] = useState(false);
  const [stateFields, setStateFields] = useState<StateFieldSummary[]>([]);
  const [stateFieldsLoading, setStateFieldsLoading] = useState(false);
  const [selectedStateField, setSelectedStateField] = useState<string | null>(null);
  const [stateMachineData, setStateMachineData] = useState<StateMachineResponse | null>(null);
  const [stateMachineLoading, setStateMachineLoading] = useState(false);

  // Living Architecture Wiki
  const [wikiData, setWikiData] = useState<WikiResponse | null>(null);
  const [wikiLoading, setWikiLoading] = useState(false);

  // Source Interview Coach (with SQLite history + STAR Script)
  const [drillTopics, setDrillTopics] = useState<DrillTopic[]>([]);
  const [drillLoading, setDrillLoading] = useState(false);
  const [selectedDrillTopicId, setSelectedDrillTopicId] = useState<string | null>(null);
  const [activeDrillRound, setActiveDrillRound] = useState(1);
  const [drillEvaluating, setDrillEvaluating] = useState(false);
  const [drillEvaluations, setDrillEvaluations] = useState<Record<string, DrillEvaluation>>({});
  const [drillHistory, setDrillHistory] = useState<DrillHistoryResponse | null>(null);
  const [starScript, setStarScript] = useState<StarScriptResponse | null>(null);
  const [starLoading, setStarLoading] = useState(false);

  // Architecture X-Ray Audit
  const [auditData, setAuditData] = useState<AuditResponse | null>(null);
  const [auditLoading, setAuditLoading] = useState(false);
  const [selectedFinding, setSelectedFinding] = useState<AuditFinding | null>(null);
  const [findingSubgraph, setFindingSubgraph] = useState<AuditFindingSubgraph | null>(null);
  const [subgraphLoading, setSubgraphLoading] = useState(false);
  const [fixPrompt, setFixPrompt] = useState<AuditFixPromptResponse | null>(null);
  const [fixPromptLoading, setFixPromptLoading] = useState(false);

  // Git Commit Comparison & Evolution Hotspots
  const [gitCommits, setGitCommits] = useState<GitCommitsResponse | null>(null);
  const [gitCommitsLoading, setGitCommitsLoading] = useState(false);
  const [gitCommitsError, setGitCommitsError] = useState<string | null>(null);
  const [evoBaseRef, setEvoBaseRef] = useState('');
  const [evoHeadRef, setEvoHeadRef] = useState('HEAD');
  const [gitCompare, setGitCompare] = useState<GitCompareResponse | null>(null);
  const [gitCompareLoading, setGitCompareLoading] = useState(false);
  const [gitCompareError, setGitCompareError] = useState<string | null>(null);
  const [selectedDiffFile, setSelectedDiffFile] = useState<string | null>(null);
  const [gitFileDiff, setGitFileDiff] = useState<GitFileDiffResponse | null>(null);
  const [gitFileDiffLoading, setGitFileDiffLoading] = useState(false);
  const [gitHotspots, setGitHotspots] = useState<GitHotspotsResponse | null>(null);
  const [gitHotspotsLoading, setGitHotspotsLoading] = useState(false);
  const [selectedHotspot, setSelectedHotspot] = useState<GitHotspotItem | null>(null);

  // Export Context Modal
  const [exportModal, setExportModal] = useState<{
    open: boolean;
    mode: 'subgraph' | 'impact' | 'git_diff' | 'tour' | 'audit';
    nodeIds: string[];
    title?: string;
    initialFormat: 'agent_md' | 'architecture_md' | 'mermaid';
  }>({ open: false, mode: 'subgraph', nodeIds: [], initialFormat: 'agent_md' });

  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
    window.setTimeout(() => setToastMsg((cur) => (cur === msg ? null : cur)), 3200);
  }, []);

  useEffect(() => {
    const onDesktopToast = (ev: Event) => {
      const detail = (ev as CustomEvent<DesktopToastPayload>).detail;
      if (detail?.message) showToast(detail.message);
    };
    window.addEventListener('codeatlas:toast', onDesktopToast);
    return () => window.removeEventListener('codeatlas:toast', onDesktopToast);
  }, [showToast]);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  // Global ⌘K / Ctrl+K shortcut for Command Palette
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const refreshRepos = useCallback(async () => {
    try {
      const [h, r, ws] = await Promise.all([
        atlasApi.health(),
        atlasApi.listRepos(),
        atlasApi.listWorkspaces().catch(() => ({ workspaces: [], total: 0 })),
      ]);
      setEngineOnline(h.status === 'ok');
      setLlmConfigured(h.llm_configured);
      setLlmModel(h.llm_model || null);
      setRepos(r.repos);
      setWorkspaces(ws.workspaces);
      return r.repos;
    } catch {
      setEngineOnline(false);
      return [];
    }
  }, []);

  useEffect(() => {
    void refreshRepos();
    return () => {
      if (pollTimerRef.current) window.clearInterval(pollTimerRef.current);
      explainAbortRef.current?.abort();
      askAbortRef.current?.abort();
    };
  }, [refreshRepos]);

  const loadSourceFile = useCallback(
    async (
      repoId: string,
      path: string,
      startLine?: number | null,
      endLine?: number | null,
      forceAnnotateRefresh = false,
    ) => {
      setSourceLoading(true);
      setSourceError(null);
      setAnnotationData(null);
      try {
        const res = await atlasApi.getFile(repoId, path, startLine, endLine);
        setSource(res);
        if (annotationsEnabled) {
          setAnnotationsLoading(true);
          try {
            const ann = await atlasApi.annotate(repoId, {
              path: res.path,
              start_line: res.window[0],
              end_line: res.window[1],
              persona,
              force_refresh: forceAnnotateRefresh,
            });
            setAnnotationData(ann);
          } finally {
            setAnnotationsLoading(false);
          }
        }
      } catch (err) {
        setSource(null);
        setSourceError(err instanceof Error ? err.message : String(err));
      } finally {
        setSourceLoading(false);
      }
    },
    [annotationsEnabled, persona],
  );

  const loadExplain = useCallback(
    (repoId: string, node: AtlasNode, personaOverride?: PersonaMode, forceRefresh = false) => {
      explainAbortRef.current?.abort();
      const controller = new AbortController();
      explainAbortRef.current = controller;

      setExplain({
        ...EMPTY_EXPLAIN,
        loading: true,
        title: `${node.name} · 正在分析`,
      });

      void atlasApi
        .streamExplain(
          repoId,
          node.id,
          { persona: personaOverride || persona, forceRefresh },
          {
            onSummary: (d) =>
              setExplain((prev) => ({
                ...prev,
                title: d.title,
                summary: d.summary,
                source: d.source,
                model: d.model,
                roleTags: d.role_tags || [],
                metrics: d.metrics || {},
              })),
            onDataflow: (d) =>
              setExplain((prev) => ({
                ...prev,
                steps: d.steps || [],
                mermaid: d.mermaid || '',
              })),
            onEvidence: (d) =>
              setExplain((prev) => ({
                ...prev,
                evidence: d.items || [],
                rejectedCount: d.rejected_count || 0,
              })),
            onRisks: (d) =>
              setExplain((prev) => ({
                ...prev,
                risks: d.items || [],
                relatedTests: d.related_tests || [],
              })),
            onDone: (d) =>
              setExplain((prev) => ({
                ...prev,
                loading: false,
                cached: d.cached,
                source: d.source || prev.source,
                model: d.model ?? prev.model,
              })),
          },
          controller.signal,
        )
        .catch((err) => {
          if (controller.signal.aborted) return;
          setExplain((prev) => ({
            ...prev,
            loading: false,
            error: err instanceof Error ? err.message : String(err),
          }));
        });
    },
    [persona],
  );

  const handleSelectNode = useCallback(
    (node: AtlasNode, repoOverride?: RepoSummary) => {
      const targetRepo = repoOverride || activeRepo;
      if (!targetRepo) return;
      setSelectedNode(node);
      loadExplain(targetRepo.id, node);
      if (node.file_path && node.level !== 'L1_MODULE' && node.kind !== 'table' && node.kind !== 'cache') {
        void loadSourceFile(targetRepo.id, node.file_path, node.start_line, node.end_line);
      } else {
        setSource(null);
        setAnnotationData(null);
      }
    },
    [activeRepo, loadExplain, loadSourceFile],
  );

  const loadGraph = useCallback(
    async (
      repo: RepoSummary,
      nextLevel: GraphLevel,
      nextFocusId: string | null = null,
      opts?: { depth?: number; heuristic?: boolean; includeTests?: boolean; selectId?: string | null },
    ) => {
      setActiveTour(null);
      setAskState(EMPTY_ASK);
      setGraphLoading(true);
      try {
        const res = await atlasApi.getGraph(repo.id, {
          level: nextLevel,
          focusId: nextFocusId,
          depth: opts?.depth ?? l3Depth,
          includeHeuristic: opts?.heuristic ?? includeHeuristic,
          includeTests: opts?.includeTests ?? includeTests,
        });
        setGraphData(res);
        setLevel(nextLevel);
        setFocusId(res.focus_id);
        if (nextLevel === 'L1') setGraphSubView('topology');

        if (nextLevel === 'L1') {
          setL1Modules(res.nodes);
          setActiveModuleId(null);
        } else if (nextLevel === 'L2') {
          setActiveModuleId(res.focus_id);
        } else if (nextLevel === 'L3') {
          const l2Crumb = res.breadcrumbs.find((b) => b.level === 'L2');
          if (l2Crumb?.id) setActiveModuleId(l2Crumb.id);
        }

        const preferredId = opts?.selectId || res.focus_id || res.nodes[0]?.id || null;
        const picked = res.nodes.find((n) => n.id === preferredId) || res.nodes[0] || null;
        if (picked) handleSelectNode(picked, repo);
      } finally {
        setGraphLoading(false);
      }
    },
    [l3Depth, includeHeuristic, includeTests, handleSelectNode],
  );

  // Data Lineage & Column State-Machine Loaders
  const loadDataLineageForAsset = useCallback(
    async (repoId: string, tableId?: string | null) => {
      setLineageLoading(true);
      try {
        const lin = await atlasApi.getDataLineage(repoId, tableId);
        setLineageData(lin);
        if (lin.center) setSelectedAssetId(lin.center.id);
        const firstCodeNode = lin.writers[0] || lin.readers[0] || lin.center;
        if (firstCodeNode) {
          setSelectedNode(firstCodeNode);
          if (firstCodeNode.file_path && firstCodeNode.kind !== 'table' && firstCodeNode.kind !== 'cache') {
            void loadSourceFile(repoId, firstCodeNode.file_path, firstCodeNode.start_line, firstCodeNode.end_line);
          }
        }
      } finally {
        setLineageLoading(false);
      }
    },
    [loadSourceFile],
  );

  const loadStateMachineForField = useCallback(
    async (repoId: string, field?: string | null) => {
      setStateMachineLoading(true);
      try {
        const sm = await atlasApi.getStateMachine(repoId, field);
        setStateMachineData(sm);
        if (sm.field) setSelectedStateField(sm.field);
      } finally {
        setStateMachineLoading(false);
      }
    },
    [],
  );

  const loadDataTablesAndStates = useCallback(
    async (repo: RepoSummary, targetTableId?: string | null) => {
      setDataAssetsLoading(true);
      setStateFieldsLoading(true);
      try {
        const [tables, states] = await Promise.all([
          atlasApi.listDataTables(repo.id),
          atlasApi.listStateFields(repo.id).catch(() => ({ repo_id: repo.id, total: 0, fields: [] })),
        ]);
        setDataAssets(tables.assets);
        setStateFields(states.fields);
        const pickId = targetTableId || tables.assets[0]?.id || null;
        if (pickId) {
          setSelectedAssetId(pickId);
          await loadDataLineageForAsset(repo.id, pickId);
        } else {
          setLineageData(null);
        }
        if (states.fields[0]) {
          await loadStateMachineForField(repo.id, states.fields[0].field);
        }
      } finally {
        setDataAssetsLoading(false);
        setStateFieldsLoading(false);
      }
    },
    [loadDataLineageForAsset, loadStateMachineForField],
  );

  const handleTraceCallLink = useCallback(
    (link: CodeCallLink) => {
      if (!activeRepo) return;
      if (link.target_kind === 'table' || link.target_kind === 'cache') {
        setActiveView('graph');
        setGraphSubView('lineage');
        void loadDataTablesAndStates(activeRepo, link.target_id);
        return;
      }
      setActiveView('graph');
      setGraphSubView('topology');
      void loadGraph(activeRepo, 'L3', link.target_id, { selectId: link.target_id });
    },
    [activeRepo, loadGraph, loadDataTablesAndStates],
  );

  const loadTours = useCallback(async (repoId: string, refresh = false) => {
    setToursLoading(true);
    try {
      const res = await atlasApi.getTours(repoId, refresh);
      setTours(res.tours);
    } catch {
      setTours([]);
    } finally {
      setToursLoading(false);
    }
  }, []);

  const handleStartTour = useCallback(
    async (tour: TourItem) => {
      if (!activeRepo || !tour.steps.length) return;
      setActiveView('graph');
      setGraphSubView('topology');
      setAskState(EMPTY_ASK);
      setActiveTour(tour);
      setTourStepIdx(0);

      const nodes: AtlasNode[] = tour.steps.map((s, idx) => ({
        id: s.node_id,
        level: 'L3_SYMBOL',
        kind: s.kind,
        name: s.name,
        qualified_name: s.title,
        parent_id: null,
        file_path: s.file_path,
        language: s.language,
        start_line: s.start_line,
        end_line: s.end_line,
        loc: Math.max(1, (s.end_line || s.start_line) - s.start_line + 1),
        is_test: false,
        metadata: {
          is_focus: idx === 0,
          signature: s.title,
          error_branches: s.error_branches || [],
        },
      }));
      const edges: AtlasEdge[] = [];
      for (let i = 0; i < tour.steps.length - 1; i++) {
        edges.push({
          id: `tour-edge-${tour.id}-${i}`,
          level: 'L3_SYMBOL',
          source_id: tour.steps[i].node_id,
          target_id: tour.steps[i + 1].node_id,
          kind: tour.steps[i + 1].edge_from_prev || 'CALLS',
          confidence: 'exact',
          weight: 1,
          evidence_file: tour.steps[i].file_path,
          evidence_line: tour.steps[i].start_line,
        });
      }
      setTourNodes(nodes);
      setTourEdges(edges);
      setSelectedNode(nodes[0]);
      if (nodes[0].file_path && nodes[0].kind !== 'table' && nodes[0].kind !== 'cache') {
        void loadSourceFile(activeRepo.id, nodes[0].file_path, nodes[0].start_line, nodes[0].end_line);
      }
      loadExplain(activeRepo.id, nodes[0]);
    },
    [activeRepo, loadSourceFile, loadExplain],
  );

  const handleTourStepChange = useCallback(
    (nextIdx: number) => {
      if (!activeRepo || !activeTour) return;
      const clamped = Math.max(0, Math.min(nextIdx, activeTour.steps.length - 1));
      setTourStepIdx(clamped);
      const stepNode = tourNodes[clamped];
      if (stepNode) {
        setSelectedNode(stepNode);
        if (stepNode.file_path && stepNode.kind !== 'table' && stepNode.kind !== 'cache') {
          void loadSourceFile(activeRepo.id, stepNode.file_path, stepNode.start_line, stepNode.end_line);
        }
        loadExplain(activeRepo.id, stepNode);
      }
    },
    [activeRepo, activeTour, tourNodes, loadSourceFile, loadExplain],
  );

  const handleSubmitAsk = useCallback(
    (question: string, isFollowUp = false) => {
      if (!activeRepo) return;
      askAbortRef.current?.abort();
      const ctrl = new AbortController();
      askAbortRef.current = ctrl;

      setActiveTour(null);
      const priorTurns = isFollowUp ? askState.turns : [];
      const historyPayload = priorTurns.flatMap((t) => [
        { role: 'user' as const, content: t.question },
        { role: 'assistant' as const, content: t.answer },
      ]);
      const pinnedIds = isFollowUp ? askState.nodes.map((n) => n.id).slice(0, 12) : [];

      setAskState((prev) => ({
        ...(isFollowUp ? prev : EMPTY_ASK),
        active: true,
        loading: true,
        question,
        answer: '',
        error: null,
        turns: priorTurns,
      }));

      let latestAnswer = '';
      let latestSource: 'llm' | 'static_fallback' | '' = '';
      let latestModel: string | null = null;
      let latestSeq: AskState['sequence'] = [];
      let latestEv: EvidenceCitation[] = [];

      void atlasApi
        .streamAsk(
          activeRepo.id,
          question,
          persona,
          {
            onSubgraph: (d) => {
              setAskState((prev) => ({ ...prev, nodes: d.nodes, edges: d.edges }));
              if (!isFollowUp && d.nodes[0]) {
                setSelectedNode(d.nodes[0]);
                if (d.nodes[0].file_path && d.nodes[0].kind !== 'table' && d.nodes[0].kind !== 'cache') {
                  void loadSourceFile(
                    activeRepo.id,
                    d.nodes[0].file_path,
                    d.nodes[0].start_line,
                    d.nodes[0].end_line,
                  );
                }
              }
            },
            onAnswer: (d) => {
              latestAnswer = d.answer;
              latestSource = d.source;
              latestModel = d.model || null;
              setAskState((prev) => ({ ...prev, answer: d.answer, source: d.source, model: d.model }));
            },
            onSequence: (d) => {
              latestSeq = d.steps;
              setAskState((prev) => ({ ...prev, sequence: d.steps }));
            },
            onEvidence: (d) => {
              latestEv = d.items;
              setAskState((prev) => ({ ...prev, evidence: d.items, rejectedCount: d.rejected_count }));
            },
            onDone: (d) =>
              setAskState((prev) => ({
                ...prev,
                loading: false,
                source: d.source || prev.source,
                model: d.model ?? prev.model,
                turns: [
                  ...priorTurns,
                  {
                    question,
                    answer: latestAnswer || prev.answer,
                    source: d.source || latestSource,
                    model: d.model ?? latestModel,
                    sequence: latestSeq,
                    evidence: latestEv,
                  },
                ],
              })),
          },
          ctrl.signal,
          { history: historyPayload, pinnedNodeIds: pinnedIds },
        )
        .catch((err) => {
          if (ctrl.signal.aborted) return;
          setAskState((prev) => ({
            ...prev,
            loading: false,
            error: err instanceof Error ? err.message : String(err),
          }));
        })
        .finally(() => {
          if (!ctrl.signal.aborted) {
            setAskState((prev) => (prev.loading ? { ...prev, loading: false } : prev));
          }
        });
    },
    [activeRepo, persona, askState.turns, askState.nodes, loadSourceFile],
  );

  // Impact Sandbox Loaders
  const loadSingleImpact = useCallback(
    async (repo: RepoSummary, nodeId: string, d = impactDepth, heur = impactIncludeHeuristic) => {
      setImpactMode('single');
      setImpactLoading(true);
      setImpactError(null);
      setImpactTargetId(nodeId);
      setActiveView('evolution');
      setEvolutionTab('impact');
      try {
        const res = await atlasApi.getImpact(repo.id, nodeId, d, heur);
        setImpactData(res);
        setSelectedImpactId(res.origin?.id || null);
        if (res.origin?.file_path) {
          void loadSourceFile(repo.id, res.origin.file_path, res.origin.start_line, res.origin.end_line);
        }
      } catch (err) {
        setImpactError(err instanceof Error ? err.message : String(err));
      } finally {
        setImpactLoading(false);
      }
    },
    [impactDepth, impactIncludeHeuristic, loadSourceFile],
  );

  const loadGitImpact = useCallback(
    async (
      repo: RepoSummary,
      gitMode: 'git_working' | 'git_head_prev',
      d = impactDepth,
      heur = impactIncludeHeuristic,
    ) => {
      setImpactMode(gitMode);
      setImpactLoading(true);
      setImpactError(null);
      setActiveView('evolution');
      setEvolutionTab('impact');
      try {
        const target = gitMode === 'git_head_prev' ? 'head_prev' : 'working_tree';
        const res = await atlasApi.getGitImpact(repo.id, target, d, heur);
        setImpactData(res);
        setSelectedImpactId(res.origin?.id || null);
        if (res.origin?.file_path) {
          void loadSourceFile(repo.id, res.origin.file_path, res.origin.start_line, res.origin.end_line);
        }
      } catch (err) {
        setImpactData(null);
        setImpactError(err instanceof Error ? err.message : String(err));
      } finally {
        setImpactLoading(false);
      }
    },
    [impactDepth, impactIncludeHeuristic, loadSourceFile],
  );

  // Living Architecture Wiki
  const loadWiki = useCallback(
    async (repo: RepoSummary, refresh = false) => {
      setWikiLoading(true);
      try {
        const w = await atlasApi.getWiki(repo.id, refresh);
        setWikiData(w);
        const firstFile = w.must_read_files[0];
        if (firstFile?.path) void loadSourceFile(repo.id, firstFile.path, 1, 45);
      } finally {
        setWikiLoading(false);
      }
    },
    [loadSourceFile],
  );

  // Source Interview Coach (Topics + SQLite Persisted History)
  const loadDrillTopicsAndHistory = useCallback(
    async (repo: RepoSummary, focusTopicId?: string | null) => {
      setDrillLoading(true);
      try {
        const [res, hist] = await Promise.all([
          atlasApi.listDrillTopics(repo.id),
          atlasApi.getDrillHistory(repo.id).catch(() => null),
        ]);
        setDrillTopics(res.topics);
        if (hist) {
          setDrillHistory(hist);
          setDrillEvaluations(hist.latest_evaluations || {});
        }
        const pick = (focusTopicId && res.topics.find((t) => t.id === focusTopicId)) || res.topics[0];
        if (pick) {
          setSelectedDrillTopicId(pick.id);
          setActiveDrillRound(1);
          const r1 = pick.rounds[0];
          if (r1) void loadSourceFile(repo.id, r1.anchor_file, r1.anchor_start, r1.anchor_end);
        }
      } finally {
        setDrillLoading(false);
      }
    },
    [loadSourceFile],
  );

  // V1.0 On-Demand Custom Node Grilling from ANY node in Graph/Wiki
  const handleGrillCustomNode = useCallback(
    async (nodeId: string) => {
      if (!activeRepo) return;
      setActiveView('quality');
      setQualityTab('drill');
      setDrillLoading(true);
      try {
        const customTopic = await atlasApi.createCustomDrill(activeRepo.id, nodeId);
        await loadDrillTopicsAndHistory(activeRepo, customTopic.id);
        showToast(`已针对「${customTopic.symbol_name}」生成 4 层源码拷打题！`);
      } catch (err) {
        showToast(`无法为该节点出题：${err instanceof Error ? err.message : String(err)}`);
      } finally {
        setDrillLoading(false);
      }
    },
    [activeRepo, loadDrillTopicsAndHistory, showToast],
  );

  // Git Evolution Loaders
  const loadDiffFile = useCallback(
    async (repoId: string, base: string, head: string, path: string) => {
      setSelectedDiffFile(path);
      setGitFileDiffLoading(true);
      try {
        const fd = await atlasApi.getGitCompareFileDiff(repoId, base, head, path);
        setGitFileDiff(fd);
      } catch {
        setGitFileDiff(null);
      } finally {
        setGitFileDiffLoading(false);
      }
      void loadSourceFile(repoId, path, 1, 80);
    },
    [loadSourceFile],
  );

  const runCommitCompare = useCallback(
    async (repoId: string, base: string, head: string) => {
      if (!base || !head) return;
      setEvoBaseRef(base);
      setEvoHeadRef(head);
      setGitCompareLoading(true);
      setGitCompareError(null);
      setGitFileDiff(null);
      setSelectedDiffFile(null);
      try {
        const cmp = await atlasApi.compareGitCommits(repoId, base, head);
        setGitCompare(cmp);
        const firstCode = cmp.changed_files.find((f) => f.is_code) || cmp.changed_files[0];
        if (firstCode) void loadDiffFile(repoId, base, head, firstCode.path);
      } catch (err) {
        setGitCompare(null);
        setGitCompareError(err instanceof Error ? err.message : String(err));
      } finally {
        setGitCompareLoading(false);
      }
    },
    [loadDiffFile],
  );

  const loadGitHotspots = useCallback(async (repoId: string) => {
    setGitHotspotsLoading(true);
    try {
      const hs = await atlasApi.getGitHotspots(repoId, 180);
      setGitHotspots(hs);
      if (hs.items[0]) setSelectedHotspot(hs.items[0]);
    } catch {
      setGitHotspots(null);
    } finally {
      setGitHotspotsLoading(false);
    }
  }, []);

  const loadGitEvolution = useCallback(
    async (repo: RepoSummary) => {
      setGitCommitsLoading(true);
      setGitCommitsError(null);
      try {
        const cm = await atlasApi.listGitCommits(repo.id, 40);
        setGitCommits(cm);
        if (cm.default_base && cm.default_head) {
          await runCommitCompare(repo.id, cm.default_base, cm.default_head);
        }
        void loadGitHotspots(repo.id);
      } catch (err) {
        setGitCommits(null);
        setGitCommitsError(err instanceof Error ? err.message : String(err));
      } finally {
        setGitCommitsLoading(false);
      }
    },
    [runCommitCompare, loadGitHotspots],
  );

  // X-Ray Audit Loaders
  const selectAuditFinding = useCallback(
    async (repoId: string, finding: AuditFinding) => {
      setSelectedFinding(finding);
      setFixPrompt(null);
      if (finding.evidence[0]) {
        void loadSourceFile(repoId, finding.evidence[0].path, finding.evidence[0].start_line, finding.evidence[0].end_line);
      }
      setSubgraphLoading(true);
      try {
        const sub = await atlasApi.getAuditFindingGraph(repoId, finding.id);
        setFindingSubgraph(sub);
      } catch {
        setFindingSubgraph(null);
      } finally {
        setSubgraphLoading(false);
      }
    },
    [loadSourceFile],
  );

  const loadAudit = useCallback(
    async (repo: RepoSummary, refresh = false) => {
      setAuditLoading(true);
      setFixPrompt(null);
      try {
        const res = await atlasApi.getAudit(repo.id, refresh);
        setAuditData(res);
        if (res.findings[0]) {
          await selectAuditFinding(repo.id, res.findings[0]);
        } else {
          setSelectedFinding(null);
          setFindingSubgraph(null);
        }
      } finally {
        setAuditLoading(false);
      }
    },
    [selectAuditFinding],
  );

  // V1.0 Incremental Sync & Watch Mode
  const handleIncrementalSync = useCallback(async () => {
    if (!activeRepo || syncing) return;
    setSyncing(true);
    try {
      const res = await atlasApi.syncRepoIncremental(activeRepo.id);
      if (res.changed) {
        showToast(
          `增量热同步完成 (${res.duration_ms}ms)：+${res.added.length} / ~${res.modified.length} / -${res.deleted.length} 文件`,
        );
        void loadGraph(activeRepo, level, focusId);
      } else {
        showToast(`文件哈希一致，无需重建 (${res.duration_ms}ms)`);
      }
      const ws = await atlasApi.getWatchStatus(activeRepo.id);
      setWatchStatus(ws);
    } finally {
      setSyncing(false);
    }
  }, [activeRepo, syncing, level, focusId, loadGraph, showToast]);

  const handleToggleWatch = useCallback(async () => {
    if (!activeRepo) return;
    if (watchStatus?.active) {
      const res = await atlasApi.stopWatch(activeRepo.id);
      setWatchStatus(res);
      showToast('已关闭目录增量热监听');
    } else {
      setSyncing(true);
      try {
        const res = await atlasApi.startWatch(activeRepo.id);
        setWatchStatus(res);
        showToast('已开启文件哈希热监听：保存代码后自动增量同步');
      } finally {
        setSyncing(false);
      }
    }
  }, [activeRepo, watchStatus, showToast]);

  // Poll watch revision while Watch Mode is active
  useEffect(() => {
    if (!activeRepo || !watchStatus?.active) return;
    const prevRev = watchStatus.revision;
    const id = window.setInterval(async () => {
      try {
        const st = await atlasApi.getWatchStatus(activeRepo.id);
        setWatchStatus(st);
        if (st.revision > prevRev) {
          showToast(`检测到本地文件变更，已自动热更新图谱 (r${st.revision})`);
          void loadGraph(activeRepo, level, focusId);
        }
      } catch {
        // ignore transient poll error
      }
    }, 3500);
    return () => window.clearInterval(id);
  }, [activeRepo, watchStatus?.active, watchStatus?.revision, level, focusId, loadGraph, showToast]);

  // V1.0 Single-File Offline Interactive HTML Report Download
  const handleDownloadHtmlReport = useCallback(
    async (repoId: string) => {
      setExportingHtml(true);
      try {
        const res = await atlasApi.getHtmlReport(repoId);
        if (isTauriDesktop()) {
          const savedPath = await saveHtmlReportNative(res.filename, res.html);
          if (savedPath) {
            showToast(`已保存离线交互报告至：${savedPath}`);
          }
          return;
        }
        const blob = new Blob([res.html], { type: 'text/html;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = res.filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        showToast(`已生成离线交互报告 ${res.filename} (${Math.round(res.byte_size / 1024)} KB)`);
      } catch (err) {
        showToast(`导出失败：${err instanceof Error ? err.message : String(err)}`);
      } finally {
        setExportingHtml(false);
      }
    },
    [showToast],
  );

  const handleOpenRepo = useCallback(
    async (repo: RepoSummary, targetView: 'graph' | 'impact' = 'graph') => {
      setActiveRepo(repo);
      setSelectedNode(null);
      setActiveTour(null);
      setAskState(EMPTY_ASK);
      setAuditData(null);
      setFindingSubgraph(null);
      setFixPrompt(null);
      setWikiData(null);
      setDataAssets([]);
      setLineageData(null);
      setStateFields([]);
      setStateMachineData(null);
      setDrillTopics([]);
      setDrillEvaluations({});
      setDrillHistory(null);
      setStarScript(null);
      setGitCommits(null);
      setGitCompare(null);
      setGitFileDiff(null);
      setGitHotspots(null);
      setSelectedHotspot(null);
      setSource(null);
      setAnnotationData(null);
      setExplain(EMPTY_EXPLAIN);

      const [l1Res, ws] = await Promise.all([
        atlasApi.getGraph(repo.id, { level: 'L1', includeHeuristic, includeTests }),
        atlasApi.getWatchStatus(repo.id).catch(() => null),
      ]);
      setL1Modules(l1Res.nodes);
      setWatchStatus(ws);
      void loadTours(repo.id, false);

      if (targetView === 'impact') {
        const l3Res = await atlasApi.getGraph(repo.id, { level: 'L3', depth: 2, includeHeuristic: false });
        const seedId = l3Res.focus_id || l3Res.nodes[0]?.id || l1Res.nodes[0]?.id;
        if (seedId) {
          await loadSingleImpact(repo, seedId, impactDepth, impactIncludeHeuristic);
          return;
        }
      }

      setGraphData(l1Res);
      setLevel('L1');
      setGraphSubView('topology');
      setFocusId(null);
      setActiveModuleId(null);
      setActiveView('graph');
      if (l1Res.nodes[0]) handleSelectNode(l1Res.nodes[0], repo);
    },
    [includeHeuristic, includeTests, impactDepth, impactIncludeHeuristic, loadSingleImpact, handleSelectNode, loadTours],
  );

  const handleStartIndex = useCallback(
    async (rootPath: string, alias?: string) => {
      setIndexingError(null);
      if (pollTimerRef.current) {
        window.clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      try {
        const started = await atlasApi.indexRepo(rootPath, alias);
        const pollOnce = async () => {
          const st = await atlasApi.getStatus(started.repo_id);
          setIndexingStatus(st);
          if (st.status === 'ready') {
            if (pollTimerRef.current) {
              window.clearInterval(pollTimerRef.current);
              pollTimerRef.current = null;
            }
            const latestRepos = await refreshRepos();
            const found = latestRepos.find((r) => r.id === started.repo_id);
            if (found) await handleOpenRepo(found, 'graph');
          } else if (st.status === 'failed') {
            if (pollTimerRef.current) {
              window.clearInterval(pollTimerRef.current);
              pollTimerRef.current = null;
            }
            setIndexingError(st.error_message || '未知解析错误');
            await refreshRepos();
          }
        };
        await pollOnce();
        pollTimerRef.current = window.setInterval(() => void pollOnce(), 400);
      } catch (err) {
        setIndexingError(err instanceof Error ? err.message : String(err));
      }
    },
    [refreshRepos, handleOpenRepo],
  );

  const handleDeleteRepo = useCallback(
    async (repoId: string) => {
      await atlasApi.deleteRepo(repoId);
      if (activeRepo?.id === repoId) {
        setActiveRepo(null);
        setGraphData(null);
        setImpactData(null);
        setAuditData(null);
        setWikiData(null);
      }
      await refreshRepos();
    },
    [activeRepo, refreshRepos],
  );

  const handleToggleAnnotations = useCallback(async () => {
    const next = !annotationsEnabled;
    setAnnotationsEnabled(next);
    if (!next || !activeRepo || !source) return;
    setAnnotationsLoading(true);
    try {
      const res = await atlasApi.annotate(activeRepo.id, {
        path: source.path,
        start_line: source.window[0],
        end_line: source.window[1],
        node_id: selectedNode?.id || null,
        persona,
      });
      setAnnotationData(res);
    } finally {
      setAnnotationsLoading(false);
    }
  }, [annotationsEnabled, activeRepo, source, selectedNode, persona]);

  const handleChangePersona = useCallback(
    (nextPersona: PersonaMode) => {
      setPersona(nextPersona);
      if (activeRepo && selectedNode) loadExplain(activeRepo.id, selectedNode, nextPersona);
      if (activeRepo && source && annotationsEnabled) {
        setAnnotationsLoading(true);
        void atlasApi
          .annotate(activeRepo.id, {
            path: source.path,
            start_line: source.window[0],
            end_line: source.window[1],
            persona: nextPersona,
          })
          .then(setAnnotationData)
          .finally(() => setAnnotationsLoading(false));
      }
    },
    [activeRepo, selectedNode, source, annotationsEnabled, loadExplain],
  );

  const handleOpenImpactFromGraph = useCallback(async () => {
    if (!activeRepo) return;
    if (selectedNode && selectedNode.level !== 'L1_MODULE' && selectedNode.kind !== 'table' && selectedNode.kind !== 'cache') {
      await loadSingleImpact(activeRepo, selectedNode.id);
      return;
    }
    const l3Res = await atlasApi.getGraph(activeRepo.id, {
      level: 'L3',
      focusId: selectedNode?.id || null,
      depth: 2,
      includeHeuristic: false,
    });
    const pick = l3Res.focus_id || l3Res.nodes[0]?.id;
    if (pick) await loadSingleImpact(activeRepo, pick);
  }, [activeRepo, selectedNode, loadSingleImpact]);

  const navigateWorkspace = useCallback(
    (target: 'wiki' | 'graph' | 'lineage' | 'impact' | 'compare' | 'hotspots' | 'audit' | 'drill') => {
      if (!activeRepo) return;
      if (target === 'wiki') {
        setActiveView('wiki');
        if (!wikiData) void loadWiki(activeRepo, false);
      } else if (target === 'graph') {
        setActiveView('graph');
        setGraphSubView('topology');
      } else if (target === 'lineage') {
        setActiveView('graph');
        setGraphSubView('lineage');
        if (!dataAssets.length) void loadDataTablesAndStates(activeRepo);
      } else if (target === 'impact') {
        setActiveView('evolution');
        setEvolutionTab('impact');
        if (!impactData) void handleOpenImpactFromGraph();
      } else if (target === 'compare' || target === 'hotspots') {
        setActiveView('evolution');
        setEvolutionTab(target);
        if (!gitCommits && !gitCommitsError) void loadGitEvolution(activeRepo);
      } else if (target === 'audit') {
        setActiveView('quality');
        setQualityTab('audit');
        if (!auditData) void loadAudit(activeRepo, false);
      } else if (target === 'drill') {
        setActiveView('quality');
        setQualityTab('drill');
        if (!drillTopics.length) void loadDrillTopicsAndHistory(activeRepo);
      }
    },
    [
      activeRepo,
      wikiData,
      dataAssets.length,
      impactData,
      gitCommits,
      gitCommitsError,
      auditData,
      drillTopics.length,
      loadWiki,
      loadDataTablesAndStates,
      handleOpenImpactFromGraph,
      loadGitEvolution,
      loadAudit,
      loadDrillTopicsAndHistory,
    ],
  );

  const handleTopViewSwitch = useCallback(
    (nextView: ViewMode) => {
      if (nextView === 'import') {
        setActiveView('import');
        return;
      }
      if (!activeRepo) return;
      if (nextView === 'wiki') navigateWorkspace('wiki');
      else if (nextView === 'graph') setActiveView('graph');
      else if (nextView === 'evolution') navigateWorkspace(evolutionTab);
      else if (nextView === 'quality') navigateWorkspace(qualityTab);
    },
    [activeRepo, evolutionTab, qualityTab, navigateWorkspace],
  );

  const displayedGraphNodes = activeTour
    ? tourNodes
    : askState.active
      ? askState.nodes
      : graphData?.nodes || [];
  const displayedGraphEdges = activeTour
    ? tourEdges
    : askState.active
      ? askState.edges
      : graphData?.edges || [];

  return (
    <div className="flex h-screen flex-col overflow-hidden">
      <TopBar
        activeView={activeView}
        onChangeView={handleTopViewSwitch}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === 'light' ? 'dark' : 'light'))}
        onOpenSettings={() => setSettingsModalOpen(true)}
        onOpenMcpConfig={() => setMcpModalOpen(true)}
        onOpenCommandPalette={() => setCommandPaletteOpen(true)}
        onExportHtmlReport={() => activeRepo && void handleDownloadHtmlReport(activeRepo.id)}
        exportingHtml={exportingHtml}
        watchStatus={watchStatus}
        syncing={syncing}
        onToggleWatch={() => void handleToggleWatch()}
        hasActiveRepo={Boolean(activeRepo)}
        hasImpactTarget={Boolean(impactData)}
        engineOnline={engineOnline}
        llmConfigured={llmConfigured}
        llmModel={llmModel}
      />

      {/* Toast Notification Strip */}
      {toastMsg && (
        <div
          data-testid="studio-toast"
          className="fixed bottom-5 right-5 z-50 rounded-[10px] px-3.5 py-2 text-[12px] font-medium"
          style={{
            background: 'var(--text-1)',
            color: 'var(--surface)',
            boxShadow: 'var(--shadow-md)',
          }}
        >
          {toastMsg}
        </div>
      )}

      {/* 1. WORKSPACE HOME + MULTI-REPO FEDERATION */}
      {activeView === 'import' && (
        <RepoImportView
          repos={repos}
          indexingStatus={indexingStatus}
          indexingError={indexingError}
          onStartIndex={handleStartIndex}
          onOpenRepo={handleOpenRepo}
          onDeleteRepo={handleDeleteRepo}
          onDownloadHtmlReport={(rid) => void handleDownloadHtmlReport(rid)}
          workspaces={workspaces}
          activeFederation={activeFederation}
          federationLoading={federationLoading}
          onCreateFederation={async (name, repoIds) => {
            setFederationLoading(true);
            try {
              const res = await atlasApi.createWorkspace({ name, repo_ids: repoIds });
              setActiveFederation(res);
              await refreshRepos();
              showToast(`已生成跨仓联邦视图：${res.workspace.name}`);
            } finally {
              setFederationLoading(false);
            }
          }}
          onOpenFederation={async (wsId) => {
            setFederationLoading(true);
            try {
              const res = await atlasApi.getWorkspaceGraph(wsId);
              setActiveFederation(res);
            } finally {
              setFederationLoading(false);
            }
          }}
          onDeleteFederation={async (wsId) => {
            await atlasApi.deleteWorkspace(wsId);
            if (activeFederation?.workspace.id === wsId) setActiveFederation(null);
            await refreshRepos();
          }}
        />
      )}

      {/* 2. LIVING ARCHITECTURE WIKI */}
      {activeView === 'wiki' && activeRepo && (
        <Suspense fallback={<WorkspaceLoader />}>
          <ArchitectureWikiView
            wiki={wikiData}
            repoRootPath={activeRepo.root_path}
            loading={wikiLoading}
            tours={tours}
            onRefreshWiki={() => void loadWiki(activeRepo, true)}
            onExportHtmlReport={() => void handleDownloadHtmlReport(activeRepo.id)}
            onJumpToFile={(p, s, e) => void loadSourceFile(activeRepo.id, p, s || 1, e || s || 1)}
            onJumpToModule={(modId) => {
              setActiveView('graph');
              setGraphSubView('topology');
              void loadGraph(activeRepo, 'L2', modId);
            }}
            onJumpToTable={(tableId) => {
              setActiveView('graph');
              setGraphSubView('lineage');
              void loadDataTablesAndStates(activeRepo, tableId);
            }}
            onStartTour={(t) => void handleStartTour(t)}
            source={source}
            sourceLoading={sourceLoading}
            sourceError={sourceError}
            annotationsEnabled={annotationsEnabled}
            annotationsLoading={annotationsLoading}
            annotationData={annotationData}
            onToggleAnnotations={() => void handleToggleAnnotations()}
            onTraceCallLink={handleTraceCallLink}
          />
        </Suspense>
      )}

      {/* 3. UNIFIED ARCHITECTURE GRAPH WORKSPACE (Topology Swimlanes | Dual-Track Sequence | Table & State-Machine Lineage) */}
      {activeView === 'graph' && activeRepo && (
        <Suspense fallback={<WorkspaceLoader />}>
          {graphSubView === 'lineage' ? (
            <div className="flex flex-1 flex-col min-h-0 overflow-hidden">
              <div
                className="flex h-10 shrink-0 items-center justify-between px-4"
                style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border)' }}
              >
                <div
                  className="inline-flex gap-0.5 rounded-[7px] p-0.5"
                  style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                >
                  <button
                    type="button"
                    data-testid="subview-topology-btn"
                    onClick={() => setGraphSubView('topology')}
                    className="inline-flex items-center gap-1 rounded-[5px] px-2.5 py-0.5 text-[11.5px] cursor-pointer"
                    style={{ color: 'var(--text-2)' }}
                  >
                    <Network size={12} />
                    拓扑泳道图
                  </button>
                  <button
                    type="button"
                    data-testid="subview-sequence-btn"
                    onClick={() => setGraphSubView('sequence')}
                    className="inline-flex items-center gap-1 rounded-[5px] px-2.5 py-0.5 text-[11.5px] cursor-pointer"
                    style={{ color: 'var(--text-2)' }}
                  >
                    <GitCommitHorizontal size={12} />
                    时序双轨图
                  </button>
                  <button
                    type="button"
                    data-testid="subview-lineage-btn"
                    className="inline-flex items-center gap-1 rounded-[5px] px-2.5 py-0.5 text-[11.5px] font-semibold cursor-pointer"
                    style={{ background: 'var(--surface)', color: 'var(--accent)', boxShadow: 'var(--shadow-xs)' }}
                  >
                    <Database size={12} />
                    数据表与状态机血缘
                  </button>
                </div>
                <span className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                  表级读写血缘 + 字段状态机流转一体化视角
                </span>
              </div>
              <DataLineageView
                repoName={activeRepo.name}
                repoRootPath={activeRepo.root_path}
                assets={dataAssets}
                assetsLoading={dataAssetsLoading}
                selectedAssetId={selectedAssetId}
                lineage={lineageData}
                lineageLoading={lineageLoading}
                stateFields={stateFields}
                stateFieldsLoading={stateFieldsLoading}
                selectedStateField={selectedStateField}
                stateMachine={stateMachineData}
                stateMachineLoading={stateMachineLoading}
                onSelectStateField={(f) => {
                  setSelectedStateField(f);
                  void loadStateMachineForField(activeRepo.id, f);
                }}
                selectedNode={selectedNode}
                onSelectAsset={(aid) => {
                  setSelectedAssetId(aid);
                  void loadDataLineageForAsset(activeRepo.id, aid);
                }}
                onSelectNode={(n) => {
                  setSelectedNode(n);
                  if (n.file_path && n.kind !== 'table' && n.kind !== 'cache') {
                    void loadSourceFile(activeRepo.id, n.file_path, n.start_line, n.end_line);
                  }
                }}
                onSelectEdge={(edge) => {
                  if (edge.evidence_file) {
                    const ln = edge.evidence_line || 1;
                    void loadSourceFile(activeRepo.id, edge.evidence_file, ln, ln);
                  }
                }}
                onJumpToGraphNode={(nodeId) => {
                  setGraphSubView('topology');
                  void loadGraph(activeRepo, 'L3', nodeId, { selectId: nodeId });
                }}
                onAnalyzeImpactNode={(nodeId) => void loadSingleImpact(activeRepo, nodeId)}
                source={source}
                sourceLoading={sourceLoading}
                sourceError={sourceError}
                annotationsEnabled={annotationsEnabled}
                annotationsLoading={annotationsLoading}
                annotationData={annotationData}
                onToggleAnnotations={() => void handleToggleAnnotations()}
                onTraceCallLink={handleTraceCallLink}
              />
            </div>
          ) : (
            <section className="flex flex-1 min-h-0 overflow-hidden" data-testid="graph-workspace-view">
              <SidebarTree
                repoId={activeRepo.id}
                l1Modules={l1Modules}
                tours={tours}
                toursLoading={toursLoading}
                activeTourId={activeTour?.id || null}
                currentLevel={level}
                currentNodes={displayedGraphNodes}
                selectedNodeId={selectedNode?.id || null}
                activeModuleId={activeModuleId}
                onSelectModule={(mod) => void loadGraph(activeRepo, 'L2', mod.id)}
                onSelectNode={(n) => handleSelectNode(n)}
                onJumpToSearchResult={(n) => {
                  if (n.level === 'L1_MODULE') void loadGraph(activeRepo, 'L2', n.id);
                  else if (n.level === 'L2_FILE') void loadGraph(activeRepo, 'L2', n.parent_id, { selectId: n.id });
                  else void loadGraph(activeRepo, 'L3', n.id, { selectId: n.id });
                }}
                onStartTour={(t) => void handleStartTour(t)}
                onRefreshTours={() => void loadTours(activeRepo.id, true)}
              />

              <GraphCanvas
                level={level}
                breadcrumbs={graphData?.breadcrumbs || [{ level: 'L1', id: null, label: activeRepo.name }]}
                nodes={displayedGraphNodes}
                edges={displayedGraphEdges}
                selectedNodeId={selectedNode?.id || null}
                l3Depth={l3Depth}
                includeHeuristic={includeHeuristic}
                includeTests={includeTests}
                hiddenTestCount={Number(graphData?.stats?.hidden_test_count ?? 0)}
                loading={graphLoading}
                subView={graphSubView}
                onChangeSubView={(nextSub) => {
                  setGraphSubView(nextSub);
                  if (nextSub === 'lineage' && !dataAssets.length) {
                    void loadDataTablesAndStates(activeRepo);
                  }
                }}
                activeTour={activeTour}
                tourStepIdx={tourStepIdx}
                onTourStepChange={handleTourStepChange}
                onExitTour={() => setActiveTour(null)}
                askActive={askState.active}
                askLoading={askState.loading}
                askQuestion={askState.question}
                askSequence={askState.sequence}
                onSubmitAsk={(q) => handleSubmitAsk(q, false)}
                onExitAsk={() => setAskState(EMPTY_ASK)}
                onSelectNode={(n) => handleSelectNode(n)}
                onDrillDownNode={(n) => {
                  if (n.level === 'L1_MODULE') void loadGraph(activeRepo, 'L2', n.id);
                  else if (n.level === 'L2_FILE') void loadGraph(activeRepo, 'L3', n.id);
                  else void loadGraph(activeRepo, 'L3', n.id, { selectId: n.id });
                }}
                onSelectEdge={(edge: AtlasEdge) => {
                  if (edge.evidence_file) {
                    const ln = edge.evidence_line || 1;
                    void loadSourceFile(activeRepo.id, edge.evidence_file, ln, ln);
                  }
                }}
                onJumpToFile={(p, line) => void loadSourceFile(activeRepo.id, p, line || 1, line || 1)}
                onChangeLevel={(nextLvl) => {
                  if (nextLvl === 'L1') void loadGraph(activeRepo, 'L1', null);
                  else if (nextLvl === 'L2') {
                    const modId = selectedNode?.level === 'L1_MODULE' ? selectedNode.id : activeModuleId || l1Modules[0]?.id || null;
                    void loadGraph(activeRepo, 'L2', modId);
                  } else {
                    const target = selectedNode && selectedNode.level !== 'L1_MODULE' ? selectedNode.id : activeModuleId || null;
                    void loadGraph(activeRepo, 'L3', target);
                  }
                }}
                onBreadcrumbClick={(c: BreadcrumbItem) => void loadGraph(activeRepo, c.level, c.id)}
                onChangeDepth={(d) => {
                  setL3Depth(d);
                  void loadGraph(activeRepo, 'L3', focusId, { depth: d });
                }}
                onToggleHeuristic={() => {
                  const next = !includeHeuristic;
                  setIncludeHeuristic(next);
                  void loadGraph(activeRepo, level, focusId, { heuristic: next });
                }}
                onToggleTests={() => {
                  const next = !includeTests;
                  setIncludeTests(next);
                  void loadGraph(activeRepo, level, focusId, { includeTests: next });
                }}
                onOpenImpact={() => void handleOpenImpactFromGraph()}
                onOpenExport={() =>
                  setExportModal({
                    open: true,
                    mode: activeTour ? 'tour' : 'subgraph',
                    nodeIds: displayedGraphNodes.map((n) => n.id),
                    title: activeTour?.title || askState.question || selectedNode?.name || activeRepo.name,
                    initialFormat: 'agent_md',
                  })
                }
              />

              <InspectorPanel
                selectedNode={selectedNode}
                repoRootPath={activeRepo.root_path}
                allNodes={displayedGraphNodes}
                allEdges={displayedGraphEdges}
                persona={persona}
                onChangePersona={handleChangePersona}
                explain={explain}
                onRefreshExplain={() => selectedNode && loadExplain(activeRepo.id, selectedNode, persona, true)}
                onGrillNode={(nid) => void handleGrillCustomNode(nid)}
                activeTour={activeTour}
                tourStepIdx={tourStepIdx}
                askState={askState}
                onFollowUpAsk={(q) => handleSubmitAsk(q, true)}
                source={source}
                sourceLoading={sourceLoading}
                sourceError={sourceError}
                annotationsEnabled={annotationsEnabled}
                annotationsLoading={annotationsLoading}
                annotationData={annotationData}
                onToggleAnnotations={() => void handleToggleAnnotations()}
                onTraceCallLink={handleTraceCallLink}
                onJumpToCitation={(ev: EvidenceCitation) =>
                  void loadSourceFile(activeRepo.id, ev.path, ev.start_line, ev.end_line)
                }
                onJumpToFile={(p, line) => void loadSourceFile(activeRepo.id, p, line || 1, line || 1)}
                onSelectNodeById={(nid) => {
                  const found = displayedGraphNodes.find((n) => n.id === nid);
                  if (found) handleSelectNode(found);
                }}
              />
            </section>
          )}
        </Suspense>
      )}

      {/* 4. UNIFIED CHANGE & EVOLUTION WORKSPACE (Impact Sandbox | Git Commit Diff | Churn Hotspots) */}
      {activeView === 'evolution' && activeRepo && (
        <div className="flex flex-1 flex-col min-h-0 overflow-hidden">
          <div
            className="flex h-10 shrink-0 items-center justify-between px-4"
            style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border)' }}
          >
            <div
              className="inline-flex gap-0.5 rounded-[7px] p-0.5"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
            >
              {(
                [
                  { k: 'impact', l: '影响面沙盘 (Blast Radius)', icon: Radar },
                  { k: 'compare', l: '提交版本对比 (Architecture Diff)', icon: GitCompareArrows },
                  { k: 'hotspots', l: '改频 × 扇入腐化热点', icon: Flame },
                ] as const
              ).map((tab) => {
                const Icon = tab.icon;
                const active = evolutionTab === tab.k;
                return (
                  <button
                    key={tab.k}
                    type="button"
                    data-testid={`evo-subtab-${tab.k}`}
                    onClick={() => navigateWorkspace(tab.k)}
                    className="inline-flex items-center gap-1.5 rounded-[5px] px-2.5 py-0.5 text-[11.5px] cursor-pointer"
                    style={{
                      background: active ? 'var(--surface)' : 'transparent',
                      color: active ? 'var(--accent)' : 'var(--text-2)',
                      fontWeight: active ? 600 : 500,
                      boxShadow: active ? 'var(--shadow-xs)' : 'none',
                    }}
                  >
                    <Icon size={12} />
                    {tab.l}
                  </button>
                );
              })}
            </div>
            <span className="hidden text-[11px] md:inline" style={{ color: 'var(--text-3)' }}>
              变更推演 · 提交差异门禁 · 历史演化热点
            </span>
          </div>

          <Suspense fallback={<WorkspaceLoader />}>
            {evolutionTab === 'impact' ? (
              <ImpactSandboxView
                repoName={activeRepo.name}
                impactMode={impactMode}
                onChangeImpactMode={(m) => {
                  if (m === 'single') {
                    if (impactTargetId) void loadSingleImpact(activeRepo, impactTargetId);
                    else void handleOpenImpactFromGraph();
                  } else {
                    void loadGitImpact(activeRepo, m);
                  }
                }}
                impact={impactData}
                impactError={impactError}
                loading={impactLoading}
                depth={impactDepth}
                includeHeuristic={impactIncludeHeuristic}
                selectedImpactId={selectedImpactId}
                source={source}
                sourceLoading={sourceLoading}
                sourceError={sourceError}
                annotationsEnabled={annotationsEnabled}
                annotationsLoading={annotationsLoading}
                annotationData={annotationData}
                onSelectImpactItem={(item: ImpactNodeItem) => {
                  setSelectedImpactId(item.id);
                  if (item.file_path) {
                    void loadSourceFile(activeRepo.id, item.file_path, item.start_line, item.end_line);
                  }
                }}
                onChangeDepth={(d) => {
                  setImpactDepth(d);
                  if (impactMode === 'single' && impactTargetId) {
                    void loadSingleImpact(activeRepo, impactTargetId, d, impactIncludeHeuristic);
                  } else if (impactMode !== 'single') {
                    void loadGitImpact(activeRepo, impactMode, d, impactIncludeHeuristic);
                  }
                }}
                onToggleHeuristic={() => {
                  const next = !impactIncludeHeuristic;
                  setImpactIncludeHeuristic(next);
                  if (impactMode === 'single' && impactTargetId) {
                    void loadSingleImpact(activeRepo, impactTargetId, impactDepth, next);
                  } else if (impactMode !== 'single') {
                    void loadGitImpact(activeRepo, impactMode, impactDepth, next);
                  }
                }}
                onBackToGraph={() => setActiveView('graph')}
                onToggleAnnotations={() => void handleToggleAnnotations()}
                onOpenExport={() =>
                  setExportModal({
                    open: true,
                    mode: impactMode === 'single' ? 'impact' : 'git_diff',
                    nodeIds: (impactData?.impacted_nodes || []).map((n) => n.id),
                    title: impactData?.git?.target_label || impactData?.origin?.name || activeRepo.name,
                    initialFormat: 'agent_md',
                  })
                }
              />
            ) : (
              <GitEvolutionView
                repoName={activeRepo.name}
                repoRootPath={activeRepo.root_path}
                initialSubMode={evolutionTab === 'hotspots' ? 'hotspots' : 'compare'}
                commitsData={gitCommits}
                commitsLoading={gitCommitsLoading}
                commitsError={gitCommitsError}
                baseRef={evoBaseRef}
                headRef={evoHeadRef}
                onChangeRefs={(b, h) => void runCommitCompare(activeRepo.id, b, h)}
                compareData={gitCompare}
                compareLoading={gitCompareLoading}
                compareError={gitCompareError}
                selectedDiffFile={selectedDiffFile}
                fileDiff={gitFileDiff}
                fileDiffLoading={gitFileDiffLoading}
                onSelectDiffFile={(p) => void loadDiffFile(activeRepo.id, evoBaseRef, evoHeadRef, p)}
                hotspotsData={gitHotspots}
                hotspotsLoading={gitHotspotsLoading}
                selectedHotspot={selectedHotspot}
                onSelectHotspot={(it) => {
                  setSelectedHotspot(it);
                  void loadSourceFile(activeRepo.id, it.file_path, 1, 80);
                }}
                onRefreshHotspots={() => void loadGitHotspots(activeRepo.id)}
                onJumpToGraphNode={(nodeId) => {
                  setActiveView('graph');
                  setGraphSubView('topology');
                  void loadGraph(activeRepo, 'L3', nodeId, { selectId: nodeId });
                }}
                onAnalyzeImpactNode={(nodeId) => void loadSingleImpact(activeRepo, nodeId)}
                source={source}
                sourceLoading={sourceLoading}
                sourceError={sourceError}
                annotationsEnabled={annotationsEnabled}
                annotationsLoading={annotationsLoading}
                annotationData={annotationData}
                onToggleAnnotations={() => void handleToggleAnnotations()}
                onTraceCallLink={handleTraceCallLink}
              />
            )}
          </Suspense>
        </div>
      )}

      {/* 5. UNIFIED QUALITY & DEFENSE WORKSPACE (Architecture X-Ray | Source Interview Coach) */}
      {activeView === 'quality' && activeRepo && (
        <div className="flex flex-1 flex-col min-h-0 overflow-hidden">
          <div
            className="flex h-10 shrink-0 items-center justify-between px-4"
            style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border)' }}
          >
            <div
              className="inline-flex gap-0.5 rounded-[7px] p-0.5"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
            >
              <button
                type="button"
                data-testid="quality-subtab-audit"
                onClick={() => navigateWorkspace('audit')}
                className="inline-flex items-center gap-1.5 rounded-[5px] px-2.5 py-0.5 text-[11.5px] cursor-pointer"
                style={{
                  background: qualityTab === 'audit' ? 'var(--surface)' : 'transparent',
                  color: qualityTab === 'audit' ? 'var(--accent)' : 'var(--text-2)',
                  fontWeight: qualityTab === 'audit' ? 600 : 500,
                  boxShadow: qualityTab === 'audit' ? 'var(--shadow-xs)' : 'none',
                }}
              >
                <ShieldAlert size={12} />
                Architecture X-Ray 静态体检
              </button>
              <button
                type="button"
                data-testid="quality-subtab-drill"
                onClick={() => navigateWorkspace('drill')}
                className="inline-flex items-center gap-1.5 rounded-[5px] px-2.5 py-0.5 text-[11.5px] cursor-pointer"
                style={{
                  background: qualityTab === 'drill' ? 'var(--surface)' : 'transparent',
                  color: qualityTab === 'drill' ? 'var(--accent)' : 'var(--text-2)',
                  fontWeight: qualityTab === 'drill' ? 600 : 500,
                  boxShadow: qualityTab === 'drill' ? 'var(--shadow-xs)' : 'none',
                }}
              >
                <GraduationCap size={12} />
                源码级 4 层答辩教练 & STAR 讲稿
              </button>
            </div>
            <span className="hidden text-[11px] md:inline" style={{ color: 'var(--text-3)' }}>
              架构风险自查 · Codex 重构单 · 源码行级面试拷打与成绩持久化
            </span>
          </div>

          <Suspense fallback={<WorkspaceLoader />}>
            {qualityTab === 'audit' ? (
              <XRayAuditView
                audit={auditData}
                repoRootPath={activeRepo.root_path}
                loading={auditLoading}
                selectedFinding={selectedFinding}
                findingSubgraph={findingSubgraph}
                subgraphLoading={subgraphLoading}
                fixPrompt={fixPrompt}
                fixPromptLoading={fixPromptLoading}
                onSelectFinding={(f: AuditFinding) => void selectAuditFinding(activeRepo.id, f)}
                onRefreshAudit={() => void loadAudit(activeRepo, true)}
                onGenerateFixPrompt={(f) => {
                  setFixPromptLoading(true);
                  void atlasApi
                    .getAuditFixPrompt(activeRepo.id, f.id)
                    .then(setFixPrompt)
                    .finally(() => setFixPromptLoading(false));
                }}
                onCloseFixPrompt={() => setFixPrompt(null)}
                onJumpToFile={(p, s, e) => void loadSourceFile(activeRepo.id, p, s, e)}
                onJumpToGraphNode={(nodeId) => {
                  setActiveView('graph');
                  setGraphSubView('topology');
                  void loadGraph(activeRepo, 'L3', nodeId, { selectId: nodeId });
                }}
                onExportArchMd={() =>
                  setExportModal({
                    open: true,
                    mode: 'audit',
                    nodeIds: [],
                    title: activeRepo.name,
                    initialFormat: 'architecture_md',
                  })
                }
                source={source}
                sourceLoading={sourceLoading}
                sourceError={sourceError}
                annotationsEnabled={annotationsEnabled}
                annotationsLoading={annotationsLoading}
                annotationData={annotationData}
                onToggleAnnotations={() => void handleToggleAnnotations()}
                onTraceCallLink={handleTraceCallLink}
              />
            ) : (
              <InterviewDrillView
                repoName={activeRepo.name}
                repoRootPath={activeRepo.root_path}
                topics={drillTopics}
                loading={drillLoading}
                selectedTopicId={selectedDrillTopicId}
                activeRoundLevel={activeDrillRound}
                evaluating={drillEvaluating}
                evaluations={drillEvaluations}
                history={drillHistory}
                starScript={starScript}
                starLoading={starLoading}
                onGenerateStarScript={(tid) => {
                  setStarLoading(true);
                  void atlasApi
                    .generateStarScript(activeRepo.id, tid)
                    .then(setStarScript)
                    .finally(() => setStarLoading(false));
                }}
                onCloseStarScript={() => setStarScript(null)}
                onSelectTopic={(t) => {
                  setSelectedDrillTopicId(t.id);
                  setActiveDrillRound(1);
                  setStarScript(null);
                  const r1 = t.rounds[0];
                  if (r1) void loadSourceFile(activeRepo.id, r1.anchor_file, r1.anchor_start, r1.anchor_end);
                }}
                onSelectRound={(t, roundLvl) => {
                  setSelectedDrillTopicId(t.id);
                  setActiveDrillRound(roundLvl);
                  const r = t.rounds.find((x) => x.level === roundLvl);
                  if (r) void loadSourceFile(activeRepo.id, r.anchor_file, r.anchor_start, r.anchor_end);
                }}
                onSubmitAnswer={(topicId, roundLevel, answer) => {
                  setDrillEvaluating(true);
                  void atlasApi
                    .evaluateDrillAnswer(activeRepo.id, {
                      topic_id: topicId,
                      round_level: roundLevel,
                      user_answer: answer,
                    })
                    .then(async (ev) => {
                      setDrillEvaluations((prev) => ({ ...prev, [`${topicId}:${roundLevel}`]: ev }));
                      const hist = await atlasApi.getDrillHistory(activeRepo.id).catch(() => null);
                      if (hist) setDrillHistory(hist);
                    })
                    .finally(() => setDrillEvaluating(false));
                }}
                source={source}
                sourceLoading={sourceLoading}
                sourceError={sourceError}
                annotationsEnabled={annotationsEnabled}
                annotationsLoading={annotationsLoading}
                annotationData={annotationData}
                onToggleAnnotations={() => void handleToggleAnnotations()}
                onTraceCallLink={handleTraceCallLink}
              />
            )}
          </Suspense>
        </div>
      )}

      {/* Modals */}
      <LlmSettingsModal
        open={settingsModalOpen}
        onClose={() => setSettingsModalOpen(false)}
        onSaved={(updated) => {
          setLlmConfigured(updated.configured);
          setLlmModel(updated.configured ? updated.chat_model : null);
          if (activeRepo && selectedNode) loadExplain(activeRepo.id, selectedNode, persona, true);
        }}
      />

      <McpConfigModal open={mcpModalOpen} onClose={() => setMcpModalOpen(false)} />

      <ExportContextModal
        open={exportModal.open}
        repoId={activeRepo?.id || null}
        mode={exportModal.mode}
        nodeIds={exportModal.nodeIds}
        title={exportModal.title}
        initialFormat={exportModal.initialFormat}
        onClose={() => setExportModal((prev) => ({ ...prev, open: false }))}
      />

      {commandPaletteOpen && (
        <Suspense fallback={null}>
          <CommandPaletteModal
            open={commandPaletteOpen}
            repoId={activeRepo?.id || null}
            repoName={activeRepo?.name || null}
            onClose={() => setCommandPaletteOpen(false)}
            onSelectNode={(n) => {
              if (!activeRepo) return;
              setActiveView('graph');
              setGraphSubView('topology');
              if (n.level === 'L1_MODULE') void loadGraph(activeRepo, 'L2', n.id);
              else if (n.level === 'L2_FILE') void loadGraph(activeRepo, 'L2', n.parent_id, { selectId: n.id });
              else void loadGraph(activeRepo, 'L3', n.id, { selectId: n.id });
            }}
            onNavigate={navigateWorkspace}
            onIncrementalSync={() => void handleIncrementalSync()}
            onExportHtml={() => activeRepo && void handleDownloadHtmlReport(activeRepo.id)}
            onToggleTheme={() => setTheme((t) => (t === 'light' ? 'dark' : 'light'))}
          />
        </Suspense>
      )}
    </div>
  );
}

export default App;
