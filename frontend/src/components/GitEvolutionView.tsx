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
  AlertTriangle,
  ArrowLeftRight,
  CheckCircle2,
  Cpu,
  Database,
  FileCode2,
  Flame,
  GitCommitHorizontal,
  GitCompareArrows,
  Loader2,
  Network,
  Radar,
  RefreshCw,
} from 'lucide-react';
import type {
  AnnotateResponse,
  CodeCallLink,
  GitCommitsResponse,
  GitCompareResponse,
  GitDiffNode,
  GitFileDiffResponse,
  GitHotspotItem,
  GitHotspotsResponse,
  SourceFileResponse,
} from '../types/atlas';
import { layoutWithDagre } from '../utils/layout';
import { CodeViewer } from './CodeViewer';

export type EvolutionSubMode = 'compare' | 'hotspots';

interface DiffNodeCardData extends Record<string, unknown> {
  diffNode: GitDiffNode;
  isSelected: boolean;
}

function DiffStudioNodeCard({ data }: NodeProps<Node<DiffNodeCardData>>) {
  const { diffNode, isSelected } = data;
  const st = diffNode.status;
  const styleMap = {
    added: { border: 'var(--ok)', badgeBg: 'var(--ok-soft)', badgeColor: 'var(--ok)', label: '+ADDED', dashed: false },
    modified: { border: 'var(--warn)', badgeBg: 'var(--warn-soft)', badgeColor: 'var(--warn)', label: '~MODIFIED', dashed: false },
    removed: { border: 'var(--danger)', badgeBg: 'var(--danger-soft)', badgeColor: 'var(--danger)', label: '-REMOVED', dashed: true },
    unchanged: { border: 'var(--border)', badgeBg: 'var(--surface-subtle)', badgeColor: 'var(--text-3)', label: 'CONTEXT', dashed: true },
  }[st];

  return (
    <div
      data-testid={`diff-graph-node-${diffNode.id}`}
      className={`studio-node w-[232px] ${isSelected ? 'is-selected' : ''}`}
      style={{
        borderColor: isSelected ? 'var(--accent)' : styleMap.border,
        borderStyle: styleMap.dashed ? 'dashed' : 'solid',
        borderWidth: st === 'unchanged' ? '1px' : '1.6px',
      }}
    >
      <Handle type="target" position={Position.Left} className="studio-handle" />
      <div
        className="flex items-center justify-between gap-1.5 px-2.5 py-1.5 text-[10.5px]"
        style={{ borderBottom: '1px solid var(--border)' }}
      >
        <span
          className="inline-flex items-center gap-1 rounded px-1.5 py-px font-mono-code text-[9.5px] font-bold"
          style={{ background: styleMap.badgeBg, color: styleMap.badgeColor }}
        >
          {diffNode.kind === 'table' ? (
            <Database size={10} />
          ) : diffNode.kind === 'cache' ? (
            <Cpu size={10} />
          ) : null}
          {styleMap.label}
        </span>
        <span className="font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
          {diffNode.insertions > 0 || diffNode.deletions > 0 ? (
            <>
              <span style={{ color: 'var(--ok)' }}>+{diffNode.insertions}</span>
              {' / '}
              <span style={{ color: 'var(--danger)' }}>-{diffNode.deletions}</span>
            </>
          ) : (
            (diffNode.language || diffNode.kind).toUpperCase()
          )}
        </span>
      </div>
      <div className="px-2.5 py-2">
        <div title={diffNode.qualified_name} className="truncate text-[12.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
          {diffNode.name}
        </div>
        <div title={diffNode.qualified_name} className="mt-0.5 truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
          {diffNode.module ? `${diffNode.module}` : diffNode.qualified_name}
          {diffNode.fan_in > 0 ? ` · 入度 ${diffNode.fan_in}` : ''}
        </div>
      </div>
      <Handle type="source" position={Position.Right} className="studio-handle" />
    </div>
  );
}

const DIFF_NODE_TYPES = { diffNode: DiffStudioNodeCard };

function CommitDiffGraphInner({
  compareData,
  selectedFilePath,
  onSelectFilePath,
}: {
  compareData: GitCompareResponse;
  selectedFilePath: string | null;
  onSelectFilePath: (path: string) => void;
}) {
  const { fitView } = useReactFlow();

  const { nodes, edges } = useMemo(() => {
    const rawNodes: Node<DiffNodeCardData>[] = compareData.diff_graph.nodes.map((n) => ({
      id: n.id,
      type: 'diffNode',
      position: { x: 0, y: 0 },
      width: 232,
      height: 82,
      data: {
        diffNode: n,
        isSelected: Boolean(selectedFilePath && n.file_path === selectedFilePath),
      },
    }));

    const rawEdges: Edge[] = compareData.diff_graph.edges.map((e) => {
      const stroke =
        e.status === 'added' ? '#059669' : e.status === 'removed' ? '#dc2626' : 'var(--edge-default)';
      const prefix = e.status === 'added' ? '+' : e.status === 'removed' ? '-' : '';
      return {
        id: e.id,
        source: e.source_id,
        target: e.target_id,
        animated: e.status === 'added',
        label: `${prefix}${e.kind}`,
        labelStyle: { fontSize: 10, fontFamily: 'var(--font-mono)', fill: stroke },
        labelBgStyle: { fill: 'var(--surface)', stroke: 'var(--border)', strokeWidth: 1 },
        labelBgPadding: [5, 2],
        labelBgBorderRadius: 99,
        style: {
          stroke,
          strokeWidth: e.status === 'unchanged' ? 1.25 : 2.1,
          strokeDasharray: e.status === 'removed' ? '5 4' : undefined,
          opacity: e.status === 'unchanged' ? 0.5 : 0.96,
        },
        markerEnd: { type: MarkerType.ArrowClosed, width: 13, height: 13, color: stroke },
        data: { evidenceFile: e.evidence_file },
      };
    });

    const laid = layoutWithDagre(rawNodes, rawEdges, {
      direction: 'LR',
      nodeWidth: 232,
      nodeHeight: 82,
      ranksep: 88,
      nodesep: 28,
    });
    return { nodes: laid, edges: rawEdges };
  }, [compareData, selectedFilePath]);

  useEffect(() => {
    if (!nodes.length) return;
    const t = window.setTimeout(() => fitView({ padding: 0.18, duration: 200 }), 70);
    return () => window.clearTimeout(t);
  }, [compareData.base.short_hash, compareData.head.short_hash, nodes.length, fitView]);

  return (
    <div className="h-full w-full" data-testid="commit-diff-graph">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={DIFF_NODE_TYPES}
        onNodeClick={(_, node) => {
          const fp = (node.data as DiffNodeCardData).diffNode.file_path;
          if (fp) onSelectFilePath(fp);
        }}
        onEdgeClick={(_, edge) => {
          const ef = (edge.data as { evidenceFile?: string } | undefined)?.evidenceFile;
          if (ef) onSelectFilePath(ef);
        }}
        fitView
        minZoom={0.2}
        maxZoom={2}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} color="var(--canvas-dot)" />
      </ReactFlow>
    </div>
  );
}

function HotspotQuadrantChart({
  hotspots,
  selectedPath,
  onSelect,
}: {
  hotspots: GitHotspotsResponse;
  selectedPath: string | null;
  onSelect: (item: GitHotspotItem) => void;
}) {
  const items = hotspots.items.slice(0, 48);
  const maxChurn = Math.max(2, ...items.map((x) => x.churn_commits));
  const maxFanIn = Math.max(4, ...items.map((x) => x.fan_in));

  const W = 720;
  const H = 310;
  const padL = 52;
  const padR = 26;
  const padT = 22;
  const padB = 42;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const toX = (c: number) => padL + (c / maxChurn) * plotW;
  const toY = (f: number) => padT + plotH - (f / maxFanIn) * plotH;

  const threshX = toX(Math.min(maxChurn, hotspots.thresholds.churn));
  const threshY = toY(Math.min(maxFanIn, hotspots.thresholds.fan_in));

  const qColor: Record<GitHotspotItem['quadrant'], string> = {
    critical_hotspot: '#dc2626',
    active_feature: '#d97706',
    stable_core: '#1d4ed8',
    quiet: '#98a2b3',
  };

  return (
    <div
      data-testid="hotspot-quadrant-chart"
      className="rounded-[12px] p-4"
      style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }}
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-[13.5px] font-bold" style={{ color: 'var(--text-1)' }}>
            Git 演化腐化矩阵：改频 (Churn) × 架构扇入 (Fan-in)
          </div>
          <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>
            统计范围：{hotspots.window_label}（扫描 {hotspots.commits_scanned} 次提交）· 气泡面积 = 代码行数 LOC
          </div>
        </div>
        <div className="flex items-center gap-3 text-[11px]">
          <span className="inline-flex items-center gap-1" style={{ color: 'var(--danger)' }}>
            <span className="h-2 w-2 rounded-full" style={{ background: '#dc2626' }} />
            腐化雷区 ({hotspots.quadrant_counts.critical_hotspot})
          </span>
          <span className="inline-flex items-center gap-1" style={{ color: 'var(--warn)' }}>
            <span className="h-2 w-2 rounded-full" style={{ background: '#d97706' }} />
            高频功能 ({hotspots.quadrant_counts.active_feature})
          </span>
          <span className="inline-flex items-center gap-1" style={{ color: 'var(--accent)' }}>
            <span className="h-2 w-2 rounded-full" style={{ background: '#1d4ed8' }} />
            稳定底座 ({hotspots.quadrant_counts.stable_core})
          </span>
        </div>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto">
        {/* Top-Right Critical Hotspot Danger Zone */}
        <rect
          x={threshX}
          y={padT}
          width={Math.max(0, padL + plotW - threshX)}
          height={Math.max(0, threshY - padT)}
          fill="rgba(220, 38, 38, 0.06)"
        />
        <text x={padL + plotW - 8} y={padT + 14} textAnchor="end" fontSize="10" fill="#dc2626" fontWeight="600">
          高改频 × 高扇入 · 腐化雷区
        </text>

        {/* Axes */}
        <line x1={padL} y1={padT} x2={padL} y2={padT + plotH} stroke="var(--border-strong)" strokeWidth="1" />
        <line x1={padL} y1={padT + plotH} x2={padL + plotW} y2={padT + plotH} stroke="var(--border-strong)" strokeWidth="1" />

        {/* Threshold dashed crosshairs */}
        <line x1={threshX} y1={padT} x2={threshX} y2={padT + plotH} stroke="var(--border-strong)" strokeWidth="1" strokeDasharray="4 4" />
        <line x1={padL} y1={threshY} x2={padL + plotW} y2={threshY} stroke="var(--border-strong)" strokeWidth="1" strokeDasharray="4 4" />

        {/* Axis labels */}
        <text x={padL + plotW / 2} y={H - 8} textAnchor="middle" fontSize="10.5" fill="var(--text-3)">
          Git 历史修改次数 (Churn Commits) →
        </text>
        <text
          x={15}
          y={padT + plotH / 2}
          textAnchor="middle"
          fontSize="10.5"
          fill="var(--text-3)"
          transform={`rotate(-90 15 ${padT + plotH / 2})`}
        >
          架构扇入 (Fan-in) →
        </text>

        {/* X & Y Axis Ticks */}
        {[0, Math.round(maxChurn / 2), maxChurn].map((tick, ti) => (
          <text key={`xt-${ti}`} x={toX(tick)} y={padT + plotH + 14} textAnchor="middle" fontSize="9.5" fill="var(--text-3)" fontFamily="var(--font-mono)">
            {tick}
          </text>
        ))}
        {[0, Math.round(maxFanIn / 2), maxFanIn].map((tick, ti) => (
          <text key={`yt-${ti}`} x={padL - 8} y={toY(tick) + 3} textAnchor="end" fontSize="9.5" fill="var(--text-3)" fontFamily="var(--font-mono)">
            {tick}
          </text>
        ))}

        {/* Bubbles with deterministic anti-overlap jitter & collision-free labels */}
        {(() => {
          const placedLabels: Array<{ x: number; y: number }> = [];
          return items.map((it, idx) => {
            const jitterX = ((idx % 5) - 2) * (maxChurn <= 5 ? 9 : 3);
            const cx = Math.max(padL + 10, Math.min(padL + plotW - 10, toX(it.churn_commits) + jitterX));
            const cy = toY(it.fan_in);
            const r = Math.max(5.5, Math.min(17, 4.5 + Math.sqrt(Math.max(10, it.loc)) * 0.4));
            const isSel = selectedPath === it.file_path;
            const color = qColor[it.quadrant];
            const labelY = cy - r - 4;
            const collides = placedLabels.some((p) => Math.abs(p.x - cx) < 74 && Math.abs(p.y - labelY) < 14);
            const showLabel = isSel || (idx < 6 && !collides);
            if (showLabel) placedLabels.push({ x: cx, y: labelY });
            return (
              <g
                key={it.node_id}
                className="cursor-pointer"
                onClick={() => onSelect(it)}
              >
                <title>{`${it.name} — 改 ${it.churn_commits} 次 · 入度 ${it.fan_in} · ${it.loc} 行 · 风险分 ${it.hotspot_score}`}</title>
                <circle
                  cx={cx}
                  cy={cy}
                  r={r}
                  fill={color}
                  fillOpacity={isSel ? 0.85 : 0.36}
                  stroke={isSel ? 'var(--text-1)' : color}
                  strokeWidth={isSel ? 2.2 : 1.2}
                />
                {showLabel && (
                  <text
                    x={cx}
                    y={labelY}
                    textAnchor="middle"
                    fontSize="9.5"
                    fill="var(--text-1)"
                    fontFamily="var(--font-mono)"
                    fontWeight={isSel ? '700' : '500'}
                  >
                    {it.name.replace(/\.(java|ts|js|vue|py)$/i, '')}
                  </text>
                )}
              </g>
            );
          });
        })()}
      </svg>
    </div>
  );
}

interface GitEvolutionViewProps {
  repoName: string;
  repoRootPath?: string | null;
  initialSubMode?: EvolutionSubMode;
  commitsData: GitCommitsResponse | null;
  commitsLoading: boolean;
  commitsError: string | null;
  baseRef: string;
  headRef: string;
  onChangeRefs: (nextBase: string, nextHead: string) => void;
  compareData: GitCompareResponse | null;
  compareLoading: boolean;
  compareError: string | null;
  selectedDiffFile: string | null;
  fileDiff: GitFileDiffResponse | null;
  fileDiffLoading: boolean;
  onSelectDiffFile: (path: string) => void;
  hotspotsData: GitHotspotsResponse | null;
  hotspotsLoading: boolean;
  selectedHotspot: GitHotspotItem | null;
  onSelectHotspot: (item: GitHotspotItem) => void;
  onRefreshHotspots: () => void;
  onJumpToGraphNode: (nodeId: string) => void;
  onAnalyzeImpactNode: (nodeId: string) => void;
  source: SourceFileResponse | null;
  sourceLoading: boolean;
  sourceError: string | null;
  annotationsEnabled: boolean;
  annotationsLoading: boolean;
  annotationData: AnnotateResponse | null;
  onToggleAnnotations: () => void;
  onTraceCallLink: (link: CodeCallLink) => void;
}

export function GitEvolutionView({
  repoName,
  repoRootPath,
  initialSubMode = 'compare',
  commitsData,
  commitsLoading,
  commitsError,
  baseRef,
  headRef,
  onChangeRefs,
  compareData,
  compareLoading,
  compareError,
  selectedDiffFile,
  fileDiff,
  fileDiffLoading,
  onSelectDiffFile,
  hotspotsData,
  hotspotsLoading,
  selectedHotspot,
  onSelectHotspot,
  onRefreshHotspots,
  onJumpToGraphNode,
  onAnalyzeImpactNode,
  source,
  sourceLoading,
  sourceError,
  annotationsEnabled,
  annotationsLoading,
  annotationData,
  onToggleAnnotations,
  onTraceCallLink,
}: GitEvolutionViewProps) {
  const [subMode, setSubMode] = useState<EvolutionSubMode>(initialSubMode);
  const [rightTab, setRightTab] = useState<'diff' | 'source'>('diff');

  useEffect(() => {
    setSubMode(initialSubMode);
  }, [initialSubMode]);
  const [onlyCodeFiles, setOnlyCodeFiles] = useState(true);
  const [quadFilter, setQuadFilter] = useState<'all' | GitHotspotItem['quadrant']>('all');

  const commitOptions = commitsData?.commits || [];

  const filteredChangedFiles = useMemo(() => {
    const all = compareData?.changed_files || [];
    return onlyCodeFiles ? all.filter((f) => f.is_code) : all;
  }, [compareData, onlyCodeFiles]);

  const filteredHotspots = useMemo(() => {
    const all = hotspotsData?.items || [];
    if (quadFilter === 'all') return all;
    return all.filter((x) => x.quadrant === quadFilter);
  }, [hotspotsData, quadFilter]);

  const selectedFileSymbols = useMemo(() => {
    if (!compareData || !selectedDiffFile) return [];
    return compareData.symbol_diffs.filter((s) => s.file_path === selectedDiffFile);
  }, [compareData, selectedDiffFile]);

  const verdict = compareData?.gate.verdict;
  const verdictStyle =
    verdict === 'BLOCK'
      ? { bg: 'var(--danger-soft)', color: 'var(--danger)', border: 'var(--danger-border)', label: 'BLOCK · 门禁阻断' }
      : verdict === 'WARN'
        ? { bg: 'var(--warn-soft)', color: 'var(--warn)', border: 'var(--warn-border)', label: 'WARN · 风险提醒' }
        : { bg: 'var(--ok-soft)', color: 'var(--ok)', border: 'var(--ok-border)', label: 'PASS · 门禁通过' };

  if (commitsError) {
    return (
      <section className="studio-dot-grid flex flex-1 items-center justify-center p-8" data-testid="git-evolution-view">
        <div
          className="max-w-[520px] rounded-[12px] p-6 text-center"
          style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
        >
          <AlertTriangle size={28} style={{ color: 'var(--warn)' }} className="mx-auto" />
          <div className="mt-2 text-[14px] font-semibold">无法加载 Git 提交历史</div>
          <p className="mt-1 text-[12px]" style={{ color: 'var(--text-2)' }}>
            {commitsError}
          </p>
        </div>
      </section>
    );
  }

  return (
    <section className="flex flex-1 flex-col min-h-0 overflow-hidden" data-testid="git-evolution-view">
      {/* Top Sub-Toolbar: Mode Switch + Commit Pair Selector + PR Gate Verdict */}
      <div
        className="flex flex-wrap items-center justify-between gap-2.5 px-4 py-2 shrink-0"
        style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border)' }}
      >
        <div className="flex items-center gap-2.5">
          {/* SubMode Switch */}
          <div
            className="inline-flex rounded-[8px] p-0.5"
            style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
          >
            <button
              type="button"
              data-testid="evo-tab-compare"
              onClick={() => setSubMode('compare')}
              className="inline-flex items-center gap-1.5 rounded-[6px] px-2.5 py-1 text-[12px] cursor-pointer"
              style={{
                background: subMode === 'compare' ? 'var(--surface)' : 'transparent',
                color: subMode === 'compare' ? 'var(--accent)' : 'var(--text-2)',
                fontWeight: subMode === 'compare' ? 600 : 500,
                boxShadow: subMode === 'compare' ? 'var(--shadow-xs)' : 'none',
              }}
            >
              <GitCompareArrows size={13} />
              提交版本对比 (Architecture Diff)
            </button>
            <button
              type="button"
              data-testid="evo-tab-hotspots"
              onClick={() => setSubMode('hotspots')}
              className="inline-flex items-center gap-1.5 rounded-[6px] px-2.5 py-1 text-[12px] cursor-pointer"
              style={{
                background: subMode === 'hotspots' ? 'var(--surface)' : 'transparent',
                color: subMode === 'hotspots' ? 'var(--danger)' : 'var(--text-2)',
                fontWeight: subMode === 'hotspots' ? 600 : 500,
                boxShadow: subMode === 'hotspots' ? 'var(--shadow-xs)' : 'none',
              }}
            >
              <Flame size={13} />
              改频 × 扇入腐化热点
            </button>
          </div>

          {/* Commit Selector when in Compare mode */}
          {subMode === 'compare' && (
            <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
              <span className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>基线 Base:</span>
              <select
                data-testid="git-base-select"
                value={baseRef}
                onChange={(e) => onChangeRefs(e.target.value, headRef)}
                className="max-w-[235px] truncate rounded-[7px] px-2 py-1 font-mono-code text-[11.5px] outline-none"
                style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border-strong)', color: 'var(--text-1)' }}
              >
                {commitOptions.map((c) => (
                  <option key={`base-${c.hash}`} value={c.short_hash}>
                    {c.short_hash} · {c.date} · {c.subject.slice(0, 28)}
                  </option>
                ))}
              </select>

              <button
                type="button"
                title="对调 Base 与 Head 版本"
                onClick={() => {
                  if (headRef !== 'WORKING_TREE') onChangeRefs(headRef, baseRef);
                }}
                className="grid h-7 w-7 place-items-center rounded-[7px] cursor-pointer"
                style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
              >
                <ArrowLeftRight size={12.5} />
              </button>

              <span className="text-[11px] font-medium" style={{ color: 'var(--text-3)' }}>目标 Head:</span>
              <select
                data-testid="git-head-select"
                value={headRef}
                onChange={(e) => onChangeRefs(baseRef, e.target.value)}
                className="max-w-[235px] truncate rounded-[7px] px-2 py-1 font-mono-code text-[11.5px] outline-none"
                style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border-strong)', color: 'var(--text-1)' }}
              >
                <option value="WORKING_TREE">
                  WORKING_TREE · 当前工作区 ({commitsData?.working_tree_changed_count || 0} 改动)
                </option>
                {commitOptions.map((c) => (
                  <option key={`head-${c.hash}`} value={c.short_hash}>
                    {c.short_hash} · {c.date} · {c.subject.slice(0, 28)}
                  </option>
                ))}
              </select>

              {commitOptions.length >= 2 && (
                <button
                  type="button"
                  onClick={() => onChangeRefs(commitOptions[commitOptions.length - 1].short_hash, commitOptions[0].short_hash)}
                  className="rounded-[7px] px-2 py-1 text-[11px] font-medium cursor-pointer"
                  style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
                  title="对比最早记录提交与最新 HEAD 的完整架构演进"
                >
                  跨历史全景对比
                </button>
              )}
            </div>
          )}
        </div>

        {/* Right Status Badge */}
        <div className="flex items-center gap-2">
          {subMode === 'compare' && compareData && (
            <span
              data-testid="pr-gate-verdict"
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 font-mono-code text-[11px] font-bold"
              style={{
                background: verdictStyle.bg,
                color: verdictStyle.color,
                border: `1px solid ${verdictStyle.border}`,
              }}
            >
              {verdict === 'BLOCK' ? (
                <AlertOctagon size={12} />
              ) : verdict === 'WARN' ? (
                <AlertTriangle size={12} />
              ) : (
                <CheckCircle2 size={12} />
              )}
              PR 门禁 · {verdictStyle.label}
            </span>
          )}
          {subMode === 'hotspots' && (
            <button
              type="button"
              onClick={onRefreshHotspots}
              className="inline-flex items-center gap-1 rounded-[7px] px-2.5 py-1 text-[11.5px] cursor-pointer"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
            >
              <RefreshCw size={12} className={hotspotsLoading ? 'animate-spin' : ''} />
              刷新演化历史
            </button>
          )}
        </div>
      </div>

      {/* BODY: Mode A = Commit Architecture Diff */}
      {subMode === 'compare' ? (
        <div className="flex flex-1 min-h-0 overflow-hidden">
          {/* Left Sidebar: Diff KPIs + PR Architecture Gate + Changed Files */}
          <aside
            className="flex w-[294px] shrink-0 flex-col overflow-hidden"
            style={{ background: 'var(--surface)', borderRight: '1px solid var(--border)' }}
          >
            <div className="flex-1 overflow-y-auto p-3 space-y-3">
              {commitsLoading || compareLoading ? (
                <div className="flex items-center justify-center gap-2 py-10 text-[12px]" style={{ color: 'var(--text-3)' }}>
                  <Loader2 size={14} className="animate-spin" />
                  正在双快照 AST 对比架构拓扑...
                </div>
              ) : compareError ? (
                <div className="rounded-[9px] p-3 text-[12px]" style={{ background: 'var(--danger-soft)', color: 'var(--danger)', border: '1px solid var(--danger-border)' }}>
                  {compareError}
                </div>
              ) : compareData ? (
                <>
                  {/* KPI Grid */}
                  <div className="grid grid-cols-3 gap-1.5">
                    {[
                      { label: '新增符号', val: `+${compareData.summary.symbols_added}`, color: 'var(--ok)' },
                      { label: '修改符号', val: `~${compareData.summary.symbols_modified}`, color: 'var(--warn)' },
                      { label: '删除符号', val: `-${compareData.summary.symbols_removed}`, color: 'var(--danger)' },
                      { label: '新增耦合边', val: `+${compareData.summary.edges_added}`, color: 'var(--ok)' },
                      { label: '断开耦合边', val: `-${compareData.summary.edges_removed}`, color: 'var(--danger)' },
                      { label: '接口变更', val: `${compareData.summary.api_changes}`, color: 'var(--accent)' },
                    ].map((k) => (
                      <div
                        key={k.label}
                        className="rounded-[8px] px-2 py-1.5"
                        style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                      >
                        <div className="text-[10px]" style={{ color: 'var(--text-3)' }}>{k.label}</div>
                        <div className="font-mono-code text-[13px] font-bold" style={{ color: k.color }}>
                          {k.val}
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* PR Architecture Gate 5 Checks */}
                  <div
                    className="rounded-[10px] p-2.5 space-y-1.5"
                    style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                  >
                    <div className="flex items-center justify-between text-[11.5px] font-semibold">
                      <span style={{ color: 'var(--text-1)' }}>PR 架构门禁检查 (5 项)</span>
                      <span className="font-mono-code text-[10px]" style={{ color: verdictStyle.color }}>
                        {compareData.gate.verdict}
                      </span>
                    </div>
                    {compareData.gate.checks.map((chk) => {
                      const cColor =
                        chk.status === 'block' ? 'var(--danger)' : chk.status === 'warn' ? 'var(--warn)' : 'var(--ok)';
                      return (
                        <div
                          key={chk.id}
                          className="rounded-[7px] px-2 py-1.5 text-[11px]"
                          style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                        >
                          <div className="flex items-center justify-between gap-1 font-medium" style={{ color: 'var(--text-1)' }}>
                            <span className="inline-flex items-center gap-1">
                              <span className="h-1.5 w-1.5 rounded-full" style={{ background: cColor }} />
                              {chk.title}
                            </span>
                            <span className="font-mono-code text-[9.5px] uppercase font-bold" style={{ color: cColor }}>
                              {chk.status}
                            </span>
                          </div>
                          <div className="mt-0.5 text-[10.5px] leading-snug" style={{ color: 'var(--text-3)' }}>
                            {chk.detail}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Changed Files Tree */}
                  <div>
                    <div className="mb-1.5 flex items-center justify-between">
                      <span className="text-[11.5px] font-semibold" style={{ color: 'var(--text-2)' }}>
                        变更文件 ({filteredChangedFiles.length}/{compareData.summary.total_files_changed})
                      </span>
                      <button
                        type="button"
                        onClick={() => setOnlyCodeFiles((v) => !v)}
                        className="rounded px-1.5 py-0.5 text-[10px] cursor-pointer"
                        style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
                      >
                        {onlyCodeFiles ? '仅看源码' : '显示全部'}
                      </button>
                    </div>

                    {filteredChangedFiles.length === 0 ? (
                      <div className="rounded-[8px] p-3 text-center text-[11.5px]" style={{ background: 'var(--surface-subtle)', color: 'var(--text-3)' }}>
                        这两个版本间无源码文件变动
                      </div>
                    ) : (
                      <div className="space-y-1">
                        {filteredChangedFiles.map((f) => {
                          const active = selectedDiffFile === f.path;
                          const stColor =
                            f.status === 'added' ? 'var(--ok)' : f.status === 'removed' ? 'var(--danger)' : 'var(--warn)';
                          return (
                            <button
                              key={f.path}
                              type="button"
                              data-testid={`diff-file-${f.name}`}
                              onClick={() => onSelectDiffFile(f.path)}
                              className="flex w-full items-center justify-between gap-2 rounded-[7px] px-2.5 py-1.5 text-left cursor-pointer"
                              style={{
                                background: active ? 'var(--accent-soft)' : 'transparent',
                                border: `1px solid ${active ? 'var(--accent-border)' : 'transparent'}`,
                              }}
                            >
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5">
                                  <span className="font-mono-code text-[10px] font-bold" style={{ color: stColor }}>
                                    {f.status === 'added' ? 'A' : f.status === 'removed' ? 'D' : 'M'}
                                  </span>
                                  <span className="truncate font-mono-code text-[11.5px] font-medium" style={{ color: active ? 'var(--accent)' : 'var(--text-1)' }}>
                                    {f.name}
                                  </span>
                                </div>
                                <div className="truncate font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
                                  {f.module}
                                  {f.symbols_added + f.symbols_modified + f.symbols_removed > 0
                                    ? ` · +${f.symbols_added} ~${f.symbols_modified} -${f.symbols_removed} 符号`
                                    : ''}
                                </div>
                              </div>
                              <span className="shrink-0 font-mono-code text-[10px]">
                                <span style={{ color: 'var(--ok)' }}>+{f.insertions}</span>
                                {' '}
                                <span style={{ color: 'var(--danger)' }}>-{f.deletions}</span>
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </>
              ) : null}
            </div>
          </aside>

          {/* Center Canvas: Visual Architecture Diff Topology */}
          <main className="relative flex-1 min-w-0" style={{ background: 'var(--canvas-bg)' }}>
            <div className="pointer-events-none absolute left-4 right-4 top-3 z-10 flex items-center justify-between gap-2">
              <div
                className="pointer-events-auto inline-flex items-center gap-2 rounded-[9px] px-3 py-1.5 text-[11.5px]"
                style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }}
              >
                <GitCommitHorizontal size={13.5} style={{ color: 'var(--accent)' }} />
                <span className="font-mono-code font-semibold" style={{ color: 'var(--text-1)' }}>
                  {compareData?.base.short_hash || baseRef} → {compareData?.head.short_hash || headRef}
                </span>
                <span className="hidden text-[11px] xl:inline" style={{ color: 'var(--text-3)' }}>
                  · 绿框/绿线 = 新增 · 琥珀框 = 修改 · 红虚线 = 删除
                </span>
              </div>
            </div>

            {compareData && compareData.diff_graph.nodes.length > 0 ? (
              <ReactFlowProvider>
                <CommitDiffGraphInner
                  compareData={compareData}
                  selectedFilePath={selectedDiffFile}
                  onSelectFilePath={onSelectDiffFile}
                />
              </ReactFlowProvider>
            ) : (
              <div className="studio-dot-grid flex h-full items-center justify-center p-8">
                <div
                  className="max-w-[460px] rounded-[12px] p-6 text-center"
                  style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                >
                  <GitCompareArrows size={26} style={{ color: 'var(--text-3)' }} className="mx-auto" />
                  <div className="mt-2 text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>
                    {compareLoading
                      ? '正在解析两次提交的 AST 依赖拓扑差异...'
                      : '所选两个版本间没有源码拓扑差异'}
                  </div>
                  {!compareLoading && compareData && (
                    <p className="mt-1.5 text-[12px]" style={{ color: 'var(--text-2)' }}>
                      共变更 {compareData.summary.total_files_changed} 个文档/配置文件，未涉及 Java/Python/TS/Vue/SQL 源码。
                      请在上方切换更早的 Base 提交或点击「跨历史全景对比」。
                    </p>
                  )}
                </div>
              </div>
            )}
          </main>

          {/* Right Panel: Unified Red/Green File Diff + Symbol Diffs + Source */}
          <aside
            className="flex w-[442px] shrink-0 flex-col"
            style={{ background: 'var(--surface)', borderLeft: '1px solid var(--border)' }}
          >
            <div
              className="flex h-11 shrink-0 items-center justify-between px-3.5"
              style={{ borderBottom: '1px solid var(--border)' }}
            >
              <div className="flex h-full gap-3.5">
                <button
                  type="button"
                  onClick={() => setRightTab('diff')}
                  className="relative inline-flex h-full items-center text-[12px] cursor-pointer"
                  style={{
                    color: rightTab === 'diff' ? 'var(--text-1)' : 'var(--text-2)',
                    fontWeight: rightTab === 'diff' ? 600 : 500,
                  }}
                >
                  版本红绿 Diff
                  {rightTab === 'diff' && (
                    <span className="absolute bottom-0 left-0 right-0 h-0.5 rounded-t" style={{ background: 'var(--text-1)' }} />
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => setRightTab('source')}
                  className="relative inline-flex h-full items-center text-[12px] cursor-pointer"
                  style={{
                    color: rightTab === 'source' ? 'var(--text-1)' : 'var(--text-2)',
                    fontWeight: rightTab === 'source' ? 600 : 500,
                  }}
                >
                  当前完整源码
                  {rightTab === 'source' && (
                    <span className="absolute bottom-0 left-0 right-0 h-0.5 rounded-t" style={{ background: 'var(--text-1)' }} />
                  )}
                </button>
              </div>
              {fileDiff && (
                <span className="font-mono-code text-[11px]">
                  <span style={{ color: 'var(--ok)' }}>+{fileDiff.additions}</span>
                  {' / '}
                  <span style={{ color: 'var(--danger)' }}>-{fileDiff.deletions}</span>
                </span>
              )}
            </div>

            <div className="flex flex-1 flex-col gap-3 overflow-y-auto p-3.5">
              {/* Changed symbols in selected file */}
              {selectedFileSymbols.length > 0 && (
                <div
                  className="rounded-[10px] p-2.5"
                  style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                >
                  <div className="mb-1.5 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
                    该文件 AST 符号级变更 ({selectedFileSymbols.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedFileSymbols.slice(0, 12).map((s) => {
                      const col =
                        s.status === 'added' ? 'var(--ok)' : s.status === 'removed' ? 'var(--danger)' : 'var(--warn)';
                      const bg =
                        s.status === 'added' ? 'var(--ok-soft)' : s.status === 'removed' ? 'var(--danger-soft)' : 'var(--warn-soft)';
                      return (
                        <span
                          key={s.id}
                          className="rounded-[5px] px-1.5 py-0.5 font-mono-code text-[10.5px] font-medium"
                          style={{ background: bg, color: col }}
                        >
                          {s.status === 'added' ? '+' : s.status === 'removed' ? '-' : '~'} {s.name}
                          {s.route ? ` (${s.route})` : ''}
                        </span>
                      );
                    })}
                  </div>
                </div>
              )}

              {rightTab === 'diff' ? (
                fileDiffLoading ? (
                  <div className="flex items-center justify-center gap-2 py-12 text-[12px]" style={{ color: 'var(--text-3)' }}>
                    <Loader2 size={14} className="animate-spin" />
                    正在加载文件差异...
                  </div>
                ) : !fileDiff || fileDiff.lines.length === 0 ? (
                  <div
                    className="rounded-[10px] px-4 py-10 text-center text-[12px]"
                    style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-3)' }}
                  >
                    点击左侧变更文件或中央 Diff 节点，此处将展示红绿逐行差异
                  </div>
                ) : (
                  <div
                    data-testid="unified-diff-viewer"
                    className="overflow-hidden rounded-[10px]"
                    style={{ background: 'var(--code-bg)', border: '1px solid var(--border)' }}
                  >
                    <div
                      className="truncate px-3 py-1.5 font-mono-code text-[11px]"
                      style={{ background: 'var(--surface-subtle)', borderBottom: '1px solid var(--border)', color: 'var(--text-2)' }}
                      title={fileDiff.path}
                    >
                      {fileDiff.path}
                    </div>
                    <div className="max-h-[560px] overflow-auto py-1 font-mono-code text-[11px] leading-[1.65]">
                      {fileDiff.lines.map((ln, idx) => {
                        const rowBg =
                          ln.type === 'add'
                            ? 'rgba(5, 150, 105, 0.11)'
                            : ln.type === 'del'
                              ? 'rgba(220, 38, 38, 0.10)'
                              : ln.type === 'hunk'
                                ? 'var(--accent-soft)'
                                : 'transparent';
                        const signColor =
                          ln.type === 'add'
                            ? 'var(--ok)'
                            : ln.type === 'del'
                              ? 'var(--danger)'
                              : ln.type === 'hunk'
                                ? 'var(--accent)'
                                : 'var(--text-3)';
                        return (
                          <div
                            key={idx}
                            className="flex px-2 whitespace-pre-wrap break-all"
                            style={{ background: rowBg }}
                          >
                            <span className="w-8 shrink-0 select-none pr-1.5 text-right text-[10px]" style={{ color: 'var(--text-3)' }}>
                              {ln.old_line ?? ''}
                            </span>
                            <span className="w-8 shrink-0 select-none pr-1.5 text-right text-[10px]" style={{ color: 'var(--text-3)' }}>
                              {ln.new_line ?? ''}
                            </span>
                            <span className="w-4 shrink-0 select-none font-bold" style={{ color: signColor }}>
                              {ln.type === 'add' ? '+' : ln.type === 'del' ? '-' : ln.type === 'hunk' ? '@' : ' '}
                            </span>
                            <span className="flex-1" style={{ color: ln.type === 'hunk' ? 'var(--accent)' : 'var(--text-1)' }}>
                              {ln.text}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )
              ) : (
                <CodeViewer
                  source={source}
                  loading={sourceLoading}
                  error={sourceError}
                  repoRootPath={repoRootPath}
                  annotationsEnabled={annotationsEnabled}
                  annotationsLoading={annotationsLoading}
                  annotationData={annotationData}
                  onToggleAnnotations={onToggleAnnotations}
                  onTraceCallLink={onTraceCallLink}
                  maxHeight="540px"
                />
              )}
            </div>
          </aside>
        </div>
      ) : (
        /* BODY: Mode B = Churn x Fan-in Evolution Hotspots */
        <div className="flex flex-1 min-h-0 overflow-hidden">
          {/* Left Sidebar: Quadrant Filter + Top Hotspots List */}
          <aside
            className="flex w-[280px] shrink-0 flex-col"
            style={{ background: 'var(--surface)', borderRight: '1px solid var(--border)' }}
          >
            <div className="p-3" style={{ borderBottom: '1px solid var(--border)' }}>
              <div className="text-[12.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                真实演化腐化热点排行
              </div>
              <div className="mt-0.5 text-[11px]" style={{ color: 'var(--text-3)' }}>
                {repoName} · 改频 × 扇入 × 规模
              </div>

              <div className="mt-2.5 grid grid-cols-2 gap-1">
                {(
                  [
                    { k: 'all', l: `全部 (${hotspotsData?.items.length || 0})` },
                    { k: 'critical_hotspot', l: `雷区 (${hotspotsData?.quadrant_counts.critical_hotspot || 0})` },
                    { k: 'active_feature', l: `高频 (${hotspotsData?.quadrant_counts.active_feature || 0})` },
                    { k: 'stable_core', l: `底座 (${hotspotsData?.quadrant_counts.stable_core || 0})` },
                  ] as const
                ).map((q) => (
                  <button
                    key={q.k}
                    type="button"
                    onClick={() => setQuadFilter(q.k)}
                    className="rounded-[6px] px-2 py-1 text-[11px] font-medium cursor-pointer"
                    style={{
                      background: quadFilter === q.k ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                      color: quadFilter === q.k ? 'var(--accent)' : 'var(--text-2)',
                      border: `1px solid ${quadFilter === q.k ? 'var(--accent-border)' : 'var(--border)'}`,
                    }}
                  >
                    {q.l}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-2 space-y-1">
              {hotspotsLoading ? (
                <div className="flex items-center justify-center gap-2 py-10 text-[12px]" style={{ color: 'var(--text-3)' }}>
                  <Loader2 size={14} className="animate-spin" />
                  正在分析 Git 演进频次...
                </div>
              ) : (
                filteredHotspots.map((it) => {
                  const active = selectedHotspot?.node_id === it.node_id;
                  const badgeColor =
                    it.quadrant === 'critical_hotspot'
                      ? 'var(--danger)'
                      : it.quadrant === 'active_feature'
                        ? 'var(--warn)'
                        : 'var(--accent)';
                  return (
                    <button
                      key={it.node_id}
                      type="button"
                      data-testid={`hotspot-item-${it.name}`}
                      onClick={() => onSelectHotspot(it)}
                      className="flex w-full items-center justify-between gap-2 rounded-[8px] px-2.5 py-2 text-left cursor-pointer"
                      style={{
                        background: active ? 'var(--accent-soft)' : 'transparent',
                        border: `1px solid ${active ? 'var(--accent-border)' : 'transparent'}`,
                      }}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <FileCode2 size={12.5} style={{ color: badgeColor }} className="shrink-0" />
                          <span className="truncate font-mono-code text-[11.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                            {it.name}
                          </span>
                        </div>
                        <div className="mt-0.5 truncate font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
                          改 {it.churn_commits} 次 · 入度 {it.fan_in} · {it.loc} 行
                        </div>
                      </div>
                      <span
                        className="shrink-0 rounded px-1.5 py-px font-mono-code text-[10.5px] font-bold"
                        style={{ background: 'var(--surface-subtle)', color: badgeColor, border: '1px solid var(--border)' }}
                      >
                        {it.hotspot_score}
                      </span>
                    </button>
                  );
                })
              )}
            </div>
          </aside>

          {/* Center: Quadrant Scatter Plot + Leaderboard */}
          <main className="studio-dot-grid flex-1 overflow-y-auto p-5">
            <div className="mx-auto max-w-[790px] space-y-4">
              {hotspotsData && (
                <HotspotQuadrantChart
                  hotspots={hotspotsData}
                  selectedPath={selectedHotspot?.file_path || null}
                  onSelect={onSelectHotspot}
                />
              )}

              <div
                className="overflow-hidden rounded-[12px]"
                style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)' }}
              >
                <div className="px-4 py-2.5 text-[12.5px] font-semibold" style={{ borderBottom: '1px solid var(--border)' }}>
                  Top 高危演化文件明细（点击定位源码或直接推演影响面）
                </div>
                <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                  {filteredHotspots.slice(0, 12).map((it) => (
                    <div
                      key={`tbl-${it.node_id}`}
                      onClick={() => onSelectHotspot(it)}
                      className="flex items-center justify-between gap-3 px-4 py-2 text-[12px] cursor-pointer hover:bg-[var(--surface-hover)]"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-mono-code font-semibold" style={{ color: 'var(--text-1)' }}>
                          {it.name}
                        </div>
                        <div className="truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                          {it.file_path} · 最近改动 {it.last_modified}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-3 font-mono-code text-[11px]">
                        <span style={{ color: 'var(--warn)' }}>改 {it.churn_commits} 次</span>
                        <span style={{ color: 'var(--accent)' }}>入度 {it.fan_in}</span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onJumpToGraphNode(it.node_id);
                          }}
                          className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10.5px] cursor-pointer"
                          style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
                        >
                          <Network size={10.5} />
                          图谱
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onAnalyzeImpactNode(it.node_id);
                          }}
                          className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10.5px] cursor-pointer"
                          style={{ background: 'var(--accent-soft)', border: '1px solid var(--accent-border)', color: 'var(--accent)' }}
                        >
                          <Radar size={10.5} />
                          影响面
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </main>

          {/* Right Panel: Selected Hotspot Source Viewer */}
          <aside
            className="flex w-[430px] shrink-0 flex-col"
            style={{ background: 'var(--surface)', borderLeft: '1px solid var(--border)' }}
          >
            <div
              className="flex h-11 shrink-0 items-center justify-between px-3.5 text-[12.5px] font-semibold"
              style={{ borderBottom: '1px solid var(--border)' }}
            >
              <span>热点文件源码定位</span>
              {selectedHotspot && (
                <span className="font-mono-code text-[11px]" style={{ color: 'var(--danger)' }}>
                  风险指数 {selectedHotspot.hotspot_score}
                </span>
              )}
            </div>
            <div className="flex flex-1 flex-col gap-3 overflow-y-auto p-3.5">
              {selectedHotspot && (
                <div
                  className="grid grid-cols-3 gap-2 rounded-[10px] p-2.5 text-center"
                  style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                >
                  <div>
                    <div className="text-[10px]" style={{ color: 'var(--text-3)' }}>历史提交</div>
                    <div className="font-mono-code text-[13px] font-bold" style={{ color: 'var(--warn)' }}>
                      {selectedHotspot.churn_commits} 次
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px]" style={{ color: 'var(--text-3)' }}>被依赖入度</div>
                    <div className="font-mono-code text-[13px] font-bold" style={{ color: 'var(--accent)' }}>
                      {selectedHotspot.fan_in}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px]" style={{ color: 'var(--text-3)' }}>累计增删</div>
                    <div className="font-mono-code text-[12px] font-semibold">
                      <span style={{ color: 'var(--ok)' }}>+{selectedHotspot.lines_added}</span>
                      /
                      <span style={{ color: 'var(--danger)' }}>-{selectedHotspot.lines_deleted}</span>
                    </div>
                  </div>
                </div>
              )}
              <CodeViewer
                source={source}
                loading={sourceLoading}
                error={sourceError}
                repoRootPath={repoRootPath}
                annotationsEnabled={annotationsEnabled}
                annotationsLoading={annotationsLoading}
                annotationData={annotationData}
                onToggleAnnotations={onToggleAnnotations}
                onTraceCallLink={onTraceCallLink}
                maxHeight="540px"
              />
            </div>
          </aside>
        </div>
      )}
    </section>
  );
}
