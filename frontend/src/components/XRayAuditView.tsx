import { useEffect, useMemo, useState } from 'react';
import {
  Background,
  BackgroundVariant,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react';
import {
  AlertOctagon,
  Check,
  Copy,
  FileText,
  Flame,
  GitPullRequestDraft,
  Layers,
  Link2Off,
  Loader2,
  Maximize2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Wrench,
  X,
} from 'lucide-react';
import type {
  AnnotateResponse,
  AtlasNode,
  AuditCategory,
  AuditFinding,
  AuditFindingSubgraph,
  AuditFixPromptResponse,
  AuditResponse,
  CodeCallLink,
  SourceFileResponse,
} from '../types/atlas';
import { layoutWithDagre } from '../utils/layout';
import { CodeViewer } from './CodeViewer';

interface RedCycleNodeData extends Record<string, unknown> {
  atlasNode: AtlasNode;
  isSeed: boolean;
}

function RedCycleNodeCard({ data }: NodeProps<Node<RedCycleNodeData>>) {
  const { atlasNode, isSeed } = data;
  return (
    <div
      className={`studio-node w-[204px] ${isSeed ? 'is-danger' : ''}`}
      data-testid={`xray-graph-node-${atlasNode.id}`}
    >
      <Handle type="target" position={Position.Left} className="studio-handle" />
      <div
        className="flex items-center justify-between px-2.5 py-1 text-[10px]"
        style={{ borderBottom: '1px solid var(--border)', color: isSeed ? 'var(--danger)' : 'var(--text-3)' }}
      >
        <span className="font-semibold">{isSeed ? '违规焦点' : atlasNode.kind}</span>
        <span className="font-mono-code">{(atlasNode.language || '').toUpperCase()}</span>
      </div>
      <div className="px-2.5 py-1.5">
        <div className="truncate text-[12px] font-semibold" style={{ color: 'var(--text-1)' }}>
          {atlasNode.name}
        </div>
        <div className="truncate font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
          {atlasNode.file_path?.split('/').pop() || atlasNode.qualified_name}
        </div>
      </div>
      <Handle type="source" position={Position.Right} className="studio-handle" />
    </div>
  );
}

const XRAY_NODE_TYPES = { redNode: RedCycleNodeCard };

function RedCycleMiniGraph({
  subgraph,
  loading,
  heightClass = 'h-[220px]',
  onSelectNode,
}: {
  subgraph: AuditFindingSubgraph | null;
  loading: boolean;
  heightClass?: string;
  onSelectNode: (n: AtlasNode) => void;
}) {
  const { fitView } = useReactFlow();

  const { nodes, edges } = useMemo(() => {
    if (!subgraph || !subgraph.nodes.length) return { nodes: [], edges: [] };
    const rawNodes: Node<RedCycleNodeData>[] = subgraph.nodes.map((n) => ({
      id: n.id,
      type: 'redNode',
      position: { x: 0, y: 0 },
      width: 204,
      height: 70,
      data: {
        atlasNode: n,
        isSeed: Boolean(n.metadata?.is_finding_seed),
      },
    }));
    const rawEdges: Edge[] = subgraph.edges.map((e) => {
      const isHi = Boolean(e.is_highlight) || subgraph.finding.category === 'cycle' || subgraph.finding.category === 'layer_violation';
      const stroke = isHi ? '#dc2626' : '#1d4ed8';
      return {
        id: e.id,
        source: e.source_id,
        target: e.target_id,
        animated: isHi,
        label: e.kind,
        labelStyle: { fontSize: 9.5, fontFamily: 'var(--font-mono)', fill: stroke },
        labelBgStyle: { fill: 'var(--surface)', stroke: isHi ? 'var(--danger-border)' : 'var(--border)', strokeWidth: 1 },
        labelBgPadding: [4, 1],
        labelBgBorderRadius: 99,
        style: { stroke, strokeWidth: isHi ? 2.2 : 1.5 },
        markerEnd: { type: MarkerType.ArrowClosed, width: 12, height: 12, color: stroke },
      };
    });
    const laid = layoutWithDagre(rawNodes, rawEdges, {
      direction: 'LR',
      nodeWidth: 204,
      nodeHeight: 70,
      ranksep: 72,
      nodesep: 24,
    });
    return { nodes: laid, edges: rawEdges };
  }, [subgraph]);

  useEffect(() => {
    if (!nodes.length) return;
    const t = window.setTimeout(() => fitView({ padding: 0.2, duration: 180 }), 60);
    return () => window.clearTimeout(t);
  }, [subgraph?.finding.id, nodes.length, fitView]);

  if (loading) {
    return (
      <div className="flex h-[210px] items-center justify-center gap-2 text-[12px]" style={{ color: 'var(--text-3)' }}>
        <Loader2 size={14} className="animate-spin" />
        正在绘制红环违规拓扑图...
      </div>
    );
  }
  if (!nodes.length) return null;

  return (
    <div className={`${heightClass} w-full`} data-testid="xray-red-cycle-graph">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={XRAY_NODE_TYPES}
        onNodeClick={(_, node) => onSelectNode((node.data as RedCycleNodeData).atlasNode)}
        fitView
        minZoom={0.25}
        maxZoom={1.8}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={18} size={1} color="var(--canvas-dot)" />
      </ReactFlow>
    </div>
  );
}

interface XRayAuditViewProps {
  audit: AuditResponse | null;
  repoRootPath?: string | null;
  loading: boolean;
  selectedFinding: AuditFinding | null;
  findingSubgraph: AuditFindingSubgraph | null;
  subgraphLoading: boolean;
  fixPrompt: AuditFixPromptResponse | null;
  fixPromptLoading: boolean;
  onSelectFinding: (f: AuditFinding) => void;
  onRefreshAudit: () => void;
  onGenerateFixPrompt: (f: AuditFinding) => void;
  onCloseFixPrompt: () => void;
  onJumpToFile: (path: string, startLine: number, endLine: number) => void;
  onJumpToGraphNode: (nodeId: string) => void;
  onExportArchMd: () => void;
  source: SourceFileResponse | null;
  sourceLoading: boolean;
  sourceError: string | null;
  annotationsEnabled: boolean;
  annotationsLoading: boolean;
  annotationData: AnnotateResponse | null;
  onToggleAnnotations: () => void;
  onTraceCallLink: (link: CodeCallLink) => void;
}

const CATEGORY_META: Array<{
  key: AuditCategory | 'all';
  label: string;
  icon: typeof ShieldAlert;
}> = [
  { key: 'all', label: '全部体检项', icon: ShieldAlert },
  { key: 'cycle', label: '循环依赖环', icon: AlertOctagon },
  { key: 'layer_violation', label: '分层越权直连', icon: Layers },
  { key: 'untested_write_api', label: '零测试写库接口', icon: GitPullRequestDraft },
  { key: 'fragile_hotspot', label: '高扇入脆弱热点', icon: Flame },
  { key: 'dangling_api', label: '悬空前端 API', icon: Link2Off },
];

export function XRayAuditView({
  audit,
  repoRootPath,
  loading,
  selectedFinding,
  findingSubgraph,
  subgraphLoading,
  fixPrompt,
  fixPromptLoading,
  onSelectFinding,
  onRefreshAudit,
  onGenerateFixPrompt,
  onCloseFixPrompt,
  onJumpToFile,
  onJumpToGraphNode,
  onExportArchMd,
  source,
  sourceLoading,
  sourceError,
  annotationsEnabled,
  annotationsLoading,
  annotationData,
  onToggleAnnotations,
  onTraceCallLink,
}: XRayAuditViewProps) {
  const [filterCat, setFilterCat] = useState<AuditCategory | 'all'>('all');
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const [fullscreenGraph, setFullscreenGraph] = useState(false);

  const filtered = useMemo(() => {
    const all = audit?.findings || [];
    if (filterCat === 'all') return all;
    return all.filter((f) => f.category === filterCat);
  }, [audit, filterCat]);

  const score = audit?.health_score ?? 100;
  const scoreColor = score >= 80 ? 'var(--ok)' : score >= 60 ? 'var(--warn)' : 'var(--danger)';

  const handleCopyPrompt = async () => {
    if (!fixPrompt) return;
    try {
      await navigator.clipboard.writeText(fixPrompt.content);
      setCopiedPrompt(true);
      window.setTimeout(() => setCopiedPrompt(false), 1800);
    } catch {
      // fallback ignored
    }
  };

  return (
    <section className="flex flex-1 min-h-0 overflow-hidden" data-testid="xray-audit-view">
      {/* Left Sidebar: Health Score & 5 Category Filters */}
      <aside
        className="flex w-[262px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderRight: '1px solid var(--border)' }}
      >
        <div className="p-3.5" style={{ borderBottom: '1px solid var(--border)' }}>
          <div className="flex items-center justify-between">
            <span className="text-[12.5px] font-semibold">Architecture X-Ray</span>
            <button
              type="button"
              title="重新执行静态架构体检"
              onClick={onRefreshAudit}
              className="cursor-pointer"
              style={{ color: 'var(--text-3)' }}
            >
              <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            </button>
          </div>
          <div className="mt-0.5 text-[11px]" style={{ color: 'var(--text-3)' }}>
            零误报静态体检 · 红环拓扑与修复单
          </div>

          <div
            className="mt-3 rounded-[10px] p-3"
            style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
          >
            <div className="flex items-baseline justify-between">
              <span className="text-[11px]" style={{ color: 'var(--text-3)' }}>架构健康分</span>
              <span className="font-mono-code text-[22px] font-bold" style={{ color: scoreColor }}>
                {score}
                <span className="text-[12px] font-normal" style={{ color: 'var(--text-3)' }}>/100</span>
              </span>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full" style={{ background: 'var(--surface-hover)' }}>
              <div className="h-full rounded-full transition-all" style={{ width: `${score}%`, background: scoreColor }} />
            </div>
            <div className="mt-2 flex items-center justify-between font-mono-code text-[10.5px]">
              <span style={{ color: 'var(--danger)' }}>高危 {audit?.severity_counts.high ?? 0}</span>
              <span style={{ color: 'var(--warn)' }}>中危 {audit?.severity_counts.medium ?? 0}</span>
              <span style={{ color: 'var(--text-3)' }}>低危 {audit?.severity_counts.low ?? 0}</span>
            </div>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-2 py-2.5">
          <div className="px-2 pb-1 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            体检维度筛选
          </div>
          {CATEGORY_META.map((c) => {
            const Icon = c.icon;
            const active = filterCat === c.key;
            const count =
              c.key === 'all'
                ? audit?.total_findings ?? 0
                : audit?.category_counts[c.key] ?? 0;
            return (
              <button
                key={c.key}
                type="button"
                data-testid={`audit-cat-${c.key}`}
                onClick={() => setFilterCat(c.key)}
                className="mb-0.5 flex w-full items-center justify-between rounded-[7px] px-2.5 py-1.5 text-[12px] cursor-pointer"
                style={{
                  background: active ? 'var(--accent-soft)' : 'transparent',
                  color: active ? 'var(--accent)' : 'var(--text-2)',
                  fontWeight: active ? 600 : 400,
                }}
              >
                <span className="inline-flex items-center gap-2">
                  <Icon size={13} />
                  {c.label}
                </span>
                <span className="font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
                  {count}
                </span>
              </button>
            );
          })}

          <div className="mt-4 px-1.5">
            <button
              type="button"
              data-testid="export-arch-md-btn"
              onClick={onExportArchMd}
              className="flex w-full items-center justify-center gap-1.5 rounded-[8px] py-2 text-[12px] font-medium cursor-pointer"
              style={{
                background: 'var(--surface-subtle)',
                border: '1px solid var(--border-strong)',
                color: 'var(--text-1)',
              }}
            >
              <FileText size={13} />
              导出 ARCHITECTURE.md
            </button>
          </div>
        </div>
      </aside>

      {/* Center Column: Visual Red-Cycle Subgraph + Findings Cards List */}
      <main className="studio-dot-grid flex-1 overflow-y-auto p-5">
        <div className="mx-auto max-w-[790px] space-y-3.5">
          {/* V0.3 Visual Red-Cycle / Violation Subgraph Panel */}
          {selectedFinding && (
            <div
              className="overflow-hidden rounded-[12px]"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--danger-border)',
                boxShadow: 'var(--shadow-sm)',
              }}
            >
              <div
                className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5"
                style={{ background: 'var(--danger-soft)', borderBottom: '1px solid var(--danger-border)' }}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <AlertOctagon size={14} style={{ color: 'var(--danger)' }} className="shrink-0" />
                  <span className="truncate text-[12.5px] font-semibold" style={{ color: 'var(--danger)' }}>
                    违规拓扑可视化 · {selectedFinding.title}
                  </span>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    data-testid="xray-fullscreen-btn"
                    onClick={() => setFullscreenGraph(true)}
                    className="inline-flex items-center gap-1 rounded-[7px] px-2 py-1 text-[11px] font-medium cursor-pointer"
                    style={{ background: 'var(--surface)', border: '1px solid var(--danger-border)', color: 'var(--danger)' }}
                    title="全屏放大查看违规子图"
                  >
                    <Maximize2 size={11.5} />
                    全屏
                  </button>
                  <button
                    type="button"
                    data-testid="xray-fix-prompt-btn"
                    disabled={fixPromptLoading}
                    onClick={() => onGenerateFixPrompt(selectedFinding)}
                    className="inline-flex items-center gap-1.5 rounded-[7px] px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer"
                    style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
                  >
                    {fixPromptLoading ? <Loader2 size={12} className="animate-spin" /> : <Wrench size={12} />}
                    生成 Codex/Cursor 修复单
                  </button>
                </div>
              </div>
              <ReactFlowProvider>
                <RedCycleMiniGraph
                  subgraph={findingSubgraph}
                  loading={subgraphLoading}
                  onSelectNode={(n) => {
                    if (n.file_path) onJumpToFile(n.file_path, n.start_line || 1, n.end_line || n.start_line || 1);
                  }}
                />
              </ReactFlowProvider>
            </div>
          )}

          {/* Fix Prompt Drawer when generated */}
          {fixPrompt && (
            <div
              data-testid="xray-fix-prompt-panel"
              className="rounded-[12px] p-4"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--accent-border)',
                boxShadow: 'var(--shadow-md)',
              }}
            >
              <div className="mb-2 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-[12.5px] font-semibold" style={{ color: 'var(--accent)' }}>
                  <Wrench size={14} />
                  重构修复 Prompt 已就绪（~{fixPrompt.estimated_tokens} tokens · 可直接贴入 Codex / Cursor）
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    data-testid="xray-copy-fix-prompt"
                    onClick={() => void handleCopyPrompt()}
                    className="inline-flex items-center gap-1 rounded-[6px] px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer"
                    style={{ background: 'var(--accent)', color: '#fff' }}
                  >
                    {copiedPrompt ? <Check size={12} /> : <Copy size={12} />}
                    {copiedPrompt ? '已复制' : '一键复制'}
                  </button>
                  <button
                    type="button"
                    onClick={onCloseFixPrompt}
                    className="grid h-6 w-6 place-items-center rounded cursor-pointer"
                    style={{ color: 'var(--text-3)' }}
                  >
                    <X size={13} />
                  </button>
                </div>
              </div>
              <pre
                className="max-h-[200px] overflow-auto rounded-[8px] p-3 font-mono-code text-[11px] leading-[1.55] whitespace-pre-wrap"
                style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
              >
                {fixPrompt.content}
              </pre>
            </div>
          )}

          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-[15px] font-bold tracking-[-0.02em]" style={{ color: 'var(--text-1)' }}>
                {audit?.repo_name || '当前仓库'} · 架构体检诊断列表
              </h2>
              <p className="text-[11.5px]" style={{ color: 'var(--text-2)' }}>
                共检测出 {filtered.length} 条零误报、可定位至精确行号的架构风险发现
              </p>
            </div>
          </div>

          {filtered.length === 0 ? (
            <div
              className="flex flex-col items-center justify-center rounded-[12px] py-14 text-center"
              style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
            >
              <ShieldCheck size={28} style={{ color: 'var(--ok)' }} />
              <div className="mt-2 text-[14px] font-semibold">该维度未检出明显架构坏味道</div>
              <p className="mt-1 text-[12px]" style={{ color: 'var(--text-3)' }}>
                当前筛选分类下静态依赖图表现健康
              </p>
            </div>
          ) : (
            filtered.map((f) => {
              const active = selectedFinding?.id === f.id;
              const sevStyle =
                f.severity === 'high'
                  ? { label: 'HIGH', bg: 'var(--danger-soft)', color: 'var(--danger)', border: 'var(--danger-border)' }
                  : f.severity === 'medium'
                    ? { label: 'MED', bg: 'var(--warn-soft)', color: 'var(--warn)', border: 'var(--warn-border)' }
                    : { label: 'LOW', bg: 'var(--surface-subtle)', color: 'var(--text-2)', border: 'var(--border)' };

              return (
                <div
                  key={f.id}
                  data-testid={`audit-finding-${f.id}`}
                  onClick={() => onSelectFinding(f)}
                  className="rounded-[11px] p-4 transition-all cursor-pointer"
                  style={{
                    background: 'var(--surface)',
                    border: `1px solid ${active ? 'var(--accent)' : 'var(--border)'}`,
                    boxShadow: active ? 'var(--shadow-focus)' : 'var(--shadow-xs)',
                  }}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="text-[13px] font-semibold" style={{ color: 'var(--text-1)' }}>
                        {f.title}
                      </div>
                      <p className="mt-1 text-[12px] leading-[1.6]" style={{ color: 'var(--text-2)' }}>
                        {f.summary}
                      </p>
                    </div>
                    <span
                      className="shrink-0 rounded-[5px] px-2 py-0.5 font-mono-code text-[10.5px] font-semibold"
                      style={{ background: sevStyle.bg, color: sevStyle.color, border: `1px solid ${sevStyle.border}` }}
                    >
                      {sevStyle.label}
                    </span>
                  </div>

                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                    {f.evidence.map((ev, idx) => (
                      <button
                        key={`${f.id}-ev-${idx}`}
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectFinding(f);
                          onJumpToFile(ev.path, ev.start_line, ev.end_line);
                        }}
                        className="rounded-[6px] px-2 py-0.5 font-mono-code text-[11px] cursor-pointer"
                        style={{
                          background: 'var(--surface-subtle)',
                          border: '1px solid var(--border)',
                          color: 'var(--accent)',
                        }}
                      >
                        {ev.label}
                      </button>
                    ))}
                    {f.node_ids[0] && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onJumpToGraphNode(f.node_ids[0]);
                        }}
                        className="ml-auto rounded-[6px] px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                        style={{
                          background: 'var(--accent-soft)',
                          border: '1px solid var(--accent-border)',
                          color: 'var(--accent)',
                        }}
                      >
                        在图谱中定位 →
                      </button>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </main>

      {/* Right Column: Finding Evidence Source Viewer */}
      <aside
        className="flex w-[432px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderLeft: '1px solid var(--border)' }}
      >
        <div
          className="flex h-11 shrink-0 items-center justify-between px-3.5 text-[12.5px] font-semibold"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <span>证据源码定位</span>
          <span className="font-mono-code text-[11px] font-normal" style={{ color: 'var(--text-3)' }}>
            {selectedFinding?.category || '请选择左侧条目'}
          </span>
        </div>

        <div className="flex flex-1 flex-col gap-3 overflow-y-auto p-3.5">
          {selectedFinding && (
            <div
              className="rounded-[10px] p-3"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
            >
              <div className="text-[12.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                {selectedFinding.title}
              </div>
              <p className="mt-1 text-[12px] leading-[1.6]" style={{ color: 'var(--text-2)' }}>
                {selectedFinding.summary}
              </p>
            </div>
          )}

          <CodeViewer
            source={source}
            loading={sourceLoading}
            error={sourceError}
            repoRootPath={repoRootPath}
            highlightMode="danger"
            annotationsEnabled={annotationsEnabled}
            annotationsLoading={annotationsLoading}
            annotationData={annotationData}
            onToggleAnnotations={onToggleAnnotations}
            onTraceCallLink={onTraceCallLink}
            maxHeight="540px"
          />
        </div>
      </aside>

      {/* V1.0 Fullscreen Red-Cycle Modal */}
      {fullscreenGraph && selectedFinding && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-6"
          style={{ background: 'rgba(12,13,16,0.55)', backdropFilter: 'blur(3px)' }}
          onClick={() => setFullscreenGraph(false)}
        >
          <div
            className="flex h-[82vh] w-full max-w-[1160px] flex-col overflow-hidden rounded-[14px]"
            style={{ background: 'var(--surface)', border: '1px solid var(--danger-border)', boxShadow: 'var(--shadow-md)' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              className="flex items-center justify-between px-4 py-3"
              style={{ background: 'var(--danger-soft)', borderBottom: '1px solid var(--danger-border)' }}
            >
              <span className="text-[13.5px] font-semibold" style={{ color: 'var(--danger)' }}>
                违规子图全屏视图 · {selectedFinding.title}
              </span>
              <button
                type="button"
                onClick={() => setFullscreenGraph(false)}
                className="inline-flex items-center gap-1 rounded-[7px] px-2.5 py-1 text-[12px] cursor-pointer"
                style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
              >
                <X size={13} />
                关闭全屏
              </button>
            </div>
            <div className="flex-1">
              <ReactFlowProvider>
                <RedCycleMiniGraph
                  subgraph={findingSubgraph}
                  loading={subgraphLoading}
                  heightClass="h-full"
                  onSelectNode={(n) => {
                    if (n.file_path) {
                      onJumpToFile(n.file_path, n.start_line || 1, n.end_line || n.start_line || 1);
                      setFullscreenGraph(false);
                    }
                  }}
                />
              </ReactFlowProvider>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
