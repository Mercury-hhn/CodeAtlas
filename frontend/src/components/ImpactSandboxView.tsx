import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Background,
  BackgroundVariant,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react';
import {
  AlertTriangle,
  ArrowLeft,
  Copy,
  Database,
  GitCommitHorizontal,
  Maximize2,
  Minus,
  Plus,
} from 'lucide-react';
import type {
  AnnotateResponse,
  ImpactNodeItem,
  ImpactResponse,
  SourceFileResponse,
} from '../types/atlas';
import { layoutImpactGraph } from '../utils/layout';
import { CodeViewer } from './CodeViewer';

interface ImpactCardData extends Record<string, unknown> {
  item: ImpactNodeItem;
  hop: number;
  role: ImpactNodeItem['role'];
  isActive: boolean;
}

function ImpactNodeCard({ data }: NodeProps<Node<ImpactCardData>>) {
  const { item, isActive } = data;
  const roleStyle =
    item.role === 'origin'
      ? {
          cardClass: 'is-danger',
          dot: 'var(--danger)',
          label: '变更源节点',
          badge: 'Hop 0',
          badgeBg: 'var(--danger-soft)',
          badgeColor: 'var(--danger)',
          badgeBorder: 'var(--danger-border)',
        }
      : item.role === 'test'
        ? {
            cardClass: 'is-ok',
            dot: 'var(--ok)',
            label: '关联回归验证',
            badge: '必跑',
            badgeBg: 'var(--ok-soft)',
            badgeColor: 'var(--ok)',
            badgeBorder: 'var(--ok-border)',
          }
        : item.hop === 1
          ? {
              cardClass: 'is-warn',
              dot: 'var(--warn)',
              label: item.kind === 'endpoint' ? '直接调用接口' : '直接调用方',
              badge: 'Hop 1',
              badgeBg: 'var(--warn-soft)',
              badgeColor: 'var(--warn)',
              badgeBorder: 'var(--warn-border)',
            }
          : {
              cardClass: '',
              dot: 'var(--text-3)',
              label: item.kind === 'endpoint' ? '间接暴露入口' : '间接调用链',
              badge: `Hop ${item.hop}`,
              badgeBg: 'var(--surface-subtle)',
              badgeColor: 'var(--text-2)',
              badgeBorder: 'var(--border)',
            };

  return (
    <div
      data-testid={`impact-node-${item.id}`}
      className={`studio-node w-[232px] ${roleStyle.cardClass} ${isActive ? 'is-selected' : ''}`}
    >
      <Handle type="target" position={Position.Left} className="studio-handle" />
      <div
        className="flex items-center justify-between gap-1.5 px-2.5 py-1.5 text-[11px]"
        style={{ borderBottom: '1px solid var(--border)', color: 'var(--text-2)' }}
      >
        <span className="inline-flex items-center gap-1.5 font-medium truncate">
          <span className="h-[7px] w-[7px] shrink-0 rounded-full" style={{ background: roleStyle.dot }} />
          <span className="truncate">{roleStyle.label}</span>
        </span>
        <span
          className="shrink-0 rounded-[5px] px-1.5 py-px font-mono-code text-[10px] font-semibold"
          style={{
            background: roleStyle.badgeBg,
            color: roleStyle.badgeColor,
            border: `1px solid ${roleStyle.badgeBorder}`,
          }}
        >
          {roleStyle.badge}
        </span>
      </div>

      <div className="px-2.5 py-2">
        <div
          title={item.qualified_name}
          className="truncate text-[12.5px] font-semibold"
          style={{ color: 'var(--text-1)' }}
        >
          {item.name}
        </div>
        <div className="mt-0.5 truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
          {item.route
            ? `${item.http_method || 'HTTP'} ${item.route}`
            : item.module_name || item.file_path?.split('/').pop() || item.qualified_name}
        </div>
      </div>

      {item.role === 'origin' && (
        <div
          className="flex items-center justify-between rounded-b-[10px] px-2.5 py-1.5 font-mono-code text-[10.5px]"
          style={{
            borderTop: '1px solid var(--border)',
            background: 'var(--surface-subtle)',
            color: 'var(--text-2)',
          }}
        >
          <span className="truncate">{item.module_name || item.language}</span>
          <span>
            {item.start_line ? `L${item.start_line}–L${item.end_line || item.start_line}` : `${item.loc} 行`}
          </span>
        </div>
      )}
      <Handle type="source" position={Position.Right} className="studio-handle" />
    </div>
  );
}

const IMPACT_NODE_TYPES = { impactNode: ImpactNodeCard };

export type ImpactMode = 'single' | 'git_working' | 'git_head_prev';

interface ImpactSandboxViewProps {
  repoName: string;
  impactMode: ImpactMode;
  onChangeImpactMode: (m: ImpactMode) => void;
  impact: ImpactResponse | null;
  impactError: string | null;
  loading: boolean;
  depth: number;
  includeHeuristic: boolean;
  selectedImpactId: string | null;
  source: SourceFileResponse | null;
  sourceLoading: boolean;
  sourceError: string | null;
  annotationsEnabled: boolean;
  annotationsLoading: boolean;
  annotationData: AnnotateResponse | null;
  onSelectImpactItem: (item: ImpactNodeItem) => void;
  onChangeDepth: (depth: number) => void;
  onToggleHeuristic: () => void;
  onBackToGraph: () => void;
  onToggleAnnotations: () => void;
  onOpenExport: () => void;
}

function ImpactSandboxInner({
  repoName,
  impactMode,
  onChangeImpactMode,
  impact,
  impactError,
  loading,
  depth,
  includeHeuristic,
  selectedImpactId,
  source,
  sourceLoading,
  sourceError,
  annotationsEnabled,
  annotationsLoading,
  annotationData,
  onSelectImpactItem,
  onChangeDepth,
  onToggleHeuristic,
  onBackToGraph,
  onToggleAnnotations,
  onOpenExport,
}: ImpactSandboxViewProps) {
  const { fitView, zoomIn, zoomOut, getZoom } = useReactFlow();
  const [rightTab, setRightTab] = useState<'list' | 'code'>('list');
  const [zoomPct, setZoomPct] = useState(100);

  const { flowNodes, flowEdges } = useMemo(() => {
    if (!impact || !impact.impacted_nodes.length) return { flowNodes: [], flowEdges: [] };
    const nodeById = new Map(impact.impacted_nodes.map((n) => [n.id, n]));

    const rawNodes: Node<ImpactCardData>[] = impact.impacted_nodes.map((item) => ({
      id: item.id,
      type: 'impactNode',
      position: { x: 0, y: 0 },
      width: 232,
      height: item.role === 'origin' ? 112 : 84,
      data: {
        item,
        hop: item.hop,
        role: item.role,
        isActive: selectedImpactId === item.id,
      },
    }));

    const positioned = layoutImpactGraph(rawNodes);

    const edges: Edge[] = impact.edges
      .filter((e) => nodeById.has(e.source_id) && nodeById.has(e.target_id))
      .map((e) => {
        const srcItem = nodeById.get(e.source_id);
        const tgtItem = nodeById.get(e.target_id);
        const isTestEdge = srcItem?.role === 'test' || e.kind === 'TESTS';
        const isDirectOrigin = tgtItem?.role === 'origin' && !isTestEdge;
        const stroke = isTestEdge ? 'var(--ok)' : isDirectOrigin ? 'var(--danger)' : 'var(--warn)';

        return {
          id: e.id,
          source: e.source_id,
          target: e.target_id,
          type: 'default',
          style: {
            stroke,
            strokeWidth: isDirectOrigin ? 2.1 : 1.8,
            strokeDasharray: isTestEdge ? '5 3' : undefined,
          },
          markerEnd: {
            type: MarkerType.ArrowClosed,
            width: 14,
            height: 14,
            color: stroke,
          },
        };
      });

    return { flowNodes: positioned, flowEdges: edges };
  }, [impact, selectedImpactId]);

  const [rfNodes, setRfNodes, onNodesChange] = useNodesState<Node<ImpactCardData>>(flowNodes);
  const [rfEdges, setRfEdges, onEdgesChange] = useEdgesState(flowEdges);

  const structureKey = impact
    ? `${impactMode}:${impact.origin?.id || 'none'}:${impact.depth}:${impact.impacted_nodes.length}`
    : `empty:${impactMode}`;

  useEffect(() => {
    setRfNodes(flowNodes);
    setRfEdges(flowEdges);
    const t = window.setTimeout(() => fitView({ padding: 0.2, duration: 220 }), 45);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structureKey]);

  useEffect(() => {
    setRfNodes((prev) =>
      prev.map((n) => ({
        ...n,
        data: { ...n.data, isActive: selectedImpactId === n.id },
      })),
    );
  }, [selectedImpactId, setRfNodes]);

  const handleNodeClick = useCallback(
    (_: React.MouseEvent, node: Node<ImpactCardData>) => {
      onSelectImpactItem(node.data.item);
    },
    [onSelectImpactItem],
  );

  const riskBadge =
    impact?.summary.risk_level === 'high'
      ? { text: '高风险 · 多接口/核心数据波及', bg: 'var(--danger-soft)', color: 'var(--danger)', border: 'var(--danger-border)' }
      : impact?.summary.risk_level === 'medium'
        ? { text: '中风险 · 局部调用链波及', bg: 'var(--warn-soft)', color: 'var(--warn)', border: 'var(--warn-border)' }
        : { text: '低风险 · 收敛影响范围', bg: 'var(--ok-soft)', color: 'var(--ok)', border: 'var(--ok-border)' };

  return (
    <section className="flex flex-1 min-h-0 overflow-hidden" data-testid="impact-sandbox-view">
      {/* Left Sidebar: Mode Switch + Origin/Git Stats + Touched Tables */}
      <aside
        className="flex w-[262px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderRight: '1px solid var(--border)' }}
      >
        <div className="space-y-2 p-3" style={{ borderBottom: '1px solid var(--border)' }}>
          <div>
            <div className="text-[12.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
              改动影响面沙盘
            </div>
            <div className="mt-0.5 font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
              {repoName} · 反向 BFS + Git 风控
            </div>
          </div>

          <div className="flex flex-col gap-1">
            {(
              [
                { id: 'single', label: '单符号假设推演' },
                { id: 'git_working', label: 'Git 当前未提交改动' },
                { id: 'git_head_prev', label: 'Git 最近一次提交 Diff' },
              ] as const
            ).map((m) => (
              <button
                key={m.id}
                type="button"
                data-testid={`impact-mode-${m.id}`}
                onClick={() => onChangeImpactMode(m.id)}
                className="flex items-center justify-between rounded-[7px] px-2.5 py-1.5 text-left text-[11.5px] font-medium cursor-pointer"
                style={{
                  background: impactMode === m.id ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                  color: impactMode === m.id ? 'var(--accent)' : 'var(--text-2)',
                  border: `1px solid ${impactMode === m.id ? 'var(--accent-border)' : 'var(--border)'}`,
                }}
              >
                <span className="inline-flex items-center gap-1.5">
                  {m.id !== 'single' && <GitCommitHorizontal size={12.5} />}
                  {m.label}
                </span>
              </button>
            ))}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-2 py-2.5">
          <div className="px-2 pb-1 pt-1 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            {impactMode === 'single' ? '假设修改目标' : 'Git Diff 变更摘要'}
          </div>
          <div
            className="mx-1.5 mb-3 rounded-[10px] px-3 py-2.5"
            style={{
              background: 'var(--danger-soft)',
              border: '1px solid var(--danger-border)',
            }}
          >
            <div className="truncate font-mono-code text-[12px] font-semibold" style={{ color: 'var(--danger)' }}>
              {impactMode === 'single'
                ? impact?.origin?.name || '未选定目标'
                : impact?.git?.target_label || 'Git 改动扫描'}
            </div>
            <div className="mt-1 text-[11px]" style={{ color: 'var(--text-2)' }}>
              {impact?.git
                ? `改动 ${impact.git.changed_files_total} 文件 (+${impact.git.added_lines} / -${impact.git.removed_lines}) · 命中 ${impact.summary.changed_symbols_count ?? 0} 符号`
                : `反向深度 ${depth} 跳 · ${includeHeuristic ? '含启发边' : '排除 heuristic 噪声边'}`}
            </div>
            <div className="mt-2 flex items-center gap-1.5">
              {[2, 3, 4].map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => onChangeDepth(d)}
                  className="rounded px-1.5 py-0.5 font-mono-code text-[10.5px] cursor-pointer"
                  style={{
                    background: depth === d ? 'var(--danger)' : 'var(--surface)',
                    color: depth === d ? '#ffffff' : 'var(--text-2)',
                    border: '1px solid var(--danger-border)',
                  }}
                >
                  {d} 跳
                </button>
              ))}
              <button
                type="button"
                onClick={onToggleHeuristic}
                className="rounded px-1.5 py-0.5 text-[10.5px] cursor-pointer"
                style={{
                  background: 'var(--surface)',
                  color: 'var(--text-2)',
                  border: '1px solid var(--border)',
                }}
              >
                {includeHeuristic ? '去噪' : '+启发'}
              </button>
            </div>
          </div>

          {impact?.untested_warnings && impact.untested_warnings.length > 0 && (
            <div
              className="mx-1.5 mb-3 rounded-[9px] p-2.5 text-[11.5px]"
              style={{ background: 'var(--warn-soft)', border: '1px solid var(--warn-border)', color: 'var(--warn)' }}
            >
              <div className="mb-1 flex items-center gap-1 font-semibold">
                <AlertTriangle size={12.5} />
                回归覆盖预警
              </div>
              {impact.untested_warnings.map((w, i) => (
                <div key={i} className="leading-snug">{w}</div>
              ))}
            </div>
          )}

          <div className="px-2 pb-1 pt-1 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            波及范围统计
          </div>
          <div className="grid grid-cols-2 gap-2 px-1.5 py-1">
            <div className="rounded-[8px] px-2.5 py-2" style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}>
              <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>暴露接口</div>
              <div className="mt-0.5 font-mono-code text-[15px] font-bold" style={{ color: 'var(--warn)' }}>
                {impact?.summary.affected_endpoints ?? 0}
              </div>
            </div>
            <div className="rounded-[8px] px-2.5 py-2" style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}>
              <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>波及文件</div>
              <div className="mt-0.5 font-mono-code text-[15px] font-bold" style={{ color: 'var(--danger)' }}>
                {impact?.summary.affected_files ?? 0}
              </div>
            </div>
            <div className="rounded-[8px] px-2.5 py-2" style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}>
              <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>触及数据表</div>
              <div className="mt-0.5 font-mono-code text-[15px] font-bold" style={{ color: 'var(--text-1)' }}>
                {impact?.impacted_tables?.length ?? 0}
              </div>
            </div>
            <div className="rounded-[8px] px-2.5 py-2" style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}>
              <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>必跑测试</div>
              <div className="mt-0.5 font-mono-code text-[15px] font-bold" style={{ color: 'var(--ok)' }}>
                {impact?.summary.related_tests_count ?? 0}
              </div>
            </div>
          </div>

          {impact?.impacted_tables && impact.impacted_tables.length > 0 && (
            <>
              <div className="mt-2.5 px-2 pb-1 pt-1 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
                关联 SQL 表 / Redis 锁
              </div>
              <div className="mx-1.5 flex flex-wrap gap-1.5">
                {impact.impacted_tables.map((t) => (
                  <span
                    key={t.id}
                    className="inline-flex items-center gap-1 rounded-[6px] px-2 py-0.5 font-mono-code text-[10.5px]"
                    style={{
                      background: t.kind === 'table' ? 'var(--warn-soft)' : 'var(--ok-soft)',
                      color: t.kind === 'table' ? 'var(--warn)' : 'var(--ok)',
                      border: `1px solid ${t.kind === 'table' ? 'var(--warn-border)' : 'var(--ok-border)'}`,
                    }}
                  >
                    <Database size={10.5} />
                    {t.name}
                  </span>
                ))}
              </div>
            </>
          )}

          <div className="mt-2.5 px-2 pb-1 pt-1 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            建议回归验证
          </div>
          <div
            className="mx-1.5 rounded-[8px] p-2.5 font-mono-code text-[10.5px] leading-[1.6] break-all"
            style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
          >
            {impact?.summary.suggested_commands.length ? (
              impact.summary.suggested_commands.map((c) => <div key={c}>{c}</div>)
            ) : (
              <span style={{ color: 'var(--text-3)' }}>未自动匹配到测试命令，建议补充单测回归</span>
            )}
          </div>
        </div>
      </aside>

      {/* Center Canvas */}
      <main className="relative flex-1 min-w-0 overflow-hidden" style={{ background: 'var(--canvas-bg)' }}>
        <div className="pointer-events-none absolute left-4 right-4 top-3.5 z-10 flex items-center justify-between gap-2">
          <div
            className="pointer-events-auto inline-flex items-center gap-1.5 rounded-[10px] px-3 py-1.5 text-[12px]"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }}
          >
            <span style={{ color: 'var(--text-2)' }}>{repoName}</span>
            <span style={{ color: 'var(--text-3)' }}>/</span>
            <span className="font-semibold" style={{ color: 'var(--danger)' }}>
              {impactMode === 'single'
                ? `影响面推演：${impact?.origin?.name || '加载中...'}`
                : `Git 改动风控：${impact?.git?.target_label || '扫描中...'}`}
            </span>
          </div>

          <div
            className="pointer-events-auto inline-flex items-center gap-2 rounded-[10px] px-2 py-1"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }}
          >
            <span
              className="rounded-[6px] px-2 py-0.5 font-mono-code text-[10.5px] font-semibold"
              style={{ background: riskBadge.bg, color: riskBadge.color, border: `1px solid ${riskBadge.border}` }}
            >
              {riskBadge.text}
            </span>
            <button
              type="button"
              onClick={onOpenExport}
              className="inline-flex h-[26px] items-center gap-1 rounded-[7px] px-2 text-[11.5px] font-medium cursor-pointer"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
            >
              <Copy size={12} />
              复制给 Agent
            </button>
            <button
              type="button"
              onClick={onBackToGraph}
              className="inline-flex h-[26px] items-center gap-1 rounded-[7px] px-2.5 text-[11.5px] font-medium cursor-pointer"
              style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', color: 'var(--text-1)' }}
            >
              <ArrowLeft size={12} />
              返回常规图谱
            </button>
          </div>
        </div>

        <div className="h-full w-full" data-testid="impact-flow-canvas">
          {impactError ? (
            <div className="flex h-full items-center justify-center p-8">
              <div
                className="max-w-md rounded-[12px] p-5 text-center"
                style={{ background: 'var(--surface)', border: '1px solid var(--danger-border)' }}
              >
                <div className="text-[13px] font-semibold" style={{ color: 'var(--danger)' }}>
                  Git Diff 分析提示
                </div>
                <p className="mt-1.5 text-[12px]" style={{ color: 'var(--text-2)' }}>
                  {impactError}
                </p>
              </div>
            </div>
          ) : !loading && impact && impact.impacted_nodes.length === 0 ? (
            <div className="flex h-full items-center justify-center p-8">
              <div
                className="max-w-md rounded-[12px] p-5 text-center"
                style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
              >
                <div className="text-[13.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                  当前 Git 范围未命中已索引源码改动
                </div>
                <p className="mt-1.5 text-[12px]" style={{ color: 'var(--text-2)' }}>
                  {impact.git
                    ? `共检测到 ${impact.git.changed_files_total} 个变更文件，但未匹配到已索引代码符号。可尝试切换到「Git 最近一次提交 Diff」或「单符号假设推演」。`
                    : '请在架构图谱中选中任意符号后启动影响面推演。'}
                </p>
              </div>
            </div>
          ) : (
            <ReactFlow
              nodes={rfNodes}
              edges={rfEdges}
              nodeTypes={IMPACT_NODE_TYPES}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeClick={handleNodeClick}
              onMoveEnd={(_, vp) => setZoomPct(Math.round(vp.zoom * 100))}
              fitView
              minZoom={0.25}
              maxZoom={2}
              nodesConnectable={false}
              proOptions={{ hideAttribution: true }}
            >
              <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} color="var(--canvas-dot)" />
            </ReactFlow>
          )}
        </div>

        {loading && (
          <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center">
            <div
              className="rounded-[9px] px-4 py-2 text-[12px]"
              style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)', color: 'var(--text-2)' }}
            >
              正在执行 NetworkX 反向 BFS 影响面计算...
            </div>
          </div>
        )}

        <div className="pointer-events-none absolute bottom-3.5 left-4 right-4 z-10 flex items-end justify-between">
          <div
            className="pointer-events-auto inline-flex items-center gap-3.5 rounded-[9px] px-3 py-1.5 text-[11.5px]"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)', color: 'var(--text-2)' }}
          >
            <span className="inline-flex items-center gap-1.5">
              <span className="h-[7px] w-[7px] rounded-full" style={{ background: 'var(--danger)' }} />
              Hop 0 变更源
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-[7px] w-[7px] rounded-full" style={{ background: 'var(--warn)' }} />
              Hop 1 直接调用方
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-[7px] w-[7px] rounded-full" style={{ background: 'var(--text-3)' }} />
              Hop 2+ 间接入口
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-[7px] w-[7px] rounded-full" style={{ background: 'var(--ok)' }} />
              关联回归验证
            </span>
          </div>

          <div
            className="pointer-events-auto inline-flex items-center gap-0.5 rounded-[9px] p-[3px] font-mono-code text-[11px]"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)', color: 'var(--text-2)' }}
          >
            <button type="button" onClick={() => { zoomOut({ duration: 150 }); window.setTimeout(() => setZoomPct(Math.round(getZoom() * 100)), 180); }} className="grid h-[26px] w-[26px] place-items-center rounded-[6px] cursor-pointer">
              <Minus size={13} />
            </button>
            <span className="px-1.5">{zoomPct}%</span>
            <button type="button" onClick={() => { zoomIn({ duration: 150 }); window.setTimeout(() => setZoomPct(Math.round(getZoom() * 100)), 180); }} className="grid h-[26px] w-[26px] place-items-center rounded-[6px] cursor-pointer">
              <Plus size={13} />
            </button>
            <button type="button" onClick={() => { fitView({ padding: 0.2, duration: 200 }); window.setTimeout(() => setZoomPct(Math.round(getZoom() * 100)), 220); }} className="grid h-[26px] w-[26px] place-items-center rounded-[6px] cursor-pointer">
              <Maximize2 size={12.5} />
            </button>
          </div>
        </div>
      </main>

      {/* Right Inspector */}
      <aside
        className="flex w-[420px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderLeft: '1px solid var(--border)' }}
      >
        <div className="flex h-11 shrink-0 items-center justify-between px-3.5" style={{ borderBottom: '1px solid var(--border)' }}>
          <div className="flex h-full gap-4">
            <button
              type="button"
              onClick={() => setRightTab('list')}
              className="relative inline-flex h-full items-center text-[12.5px] cursor-pointer"
              style={{ color: rightTab === 'list' ? 'var(--text-1)' : 'var(--text-2)', fontWeight: rightTab === 'list' ? 600 : 500 }}
            >
              影响明细 ({impact?.impacted_nodes.length ?? 0})
              {rightTab === 'list' && <span className="absolute bottom-0 left-0 right-0 h-0.5 rounded-t" style={{ background: 'var(--text-1)' }} />}
            </button>
            <button
              type="button"
              onClick={() => setRightTab('code')}
              className="relative inline-flex h-full items-center text-[12.5px] cursor-pointer"
              style={{ color: rightTab === 'code' ? 'var(--text-1)' : 'var(--text-2)', fontWeight: rightTab === 'code' ? 600 : 500 }}
            >
              关联源码
              {rightTab === 'code' && <span className="absolute bottom-0 left-0 right-0 h-0.5 rounded-t" style={{ background: 'var(--text-1)' }} />}
            </button>
          </div>
          <span className="text-[11.5px]" style={{ color: 'var(--text-3)' }}>按波及深度排序</span>
        </div>

        <div className="flex flex-1 flex-col gap-3.5 overflow-y-auto p-3.5">
          {rightTab === 'list' ? (
            <>
              <div className="flex flex-col gap-2">
                {(impact?.impacted_nodes || []).map((item) => {
                  const active = selectedImpactId === item.id;
                  const badgeStyle =
                    item.role === 'origin'
                      ? { label: 'Hop 0', bg: 'var(--danger-soft)', color: 'var(--danger)', border: 'var(--danger-border)' }
                      : item.role === 'test'
                        ? { label: '必跑', bg: 'var(--ok-soft)', color: 'var(--ok)', border: 'var(--ok-border)' }
                        : item.hop === 1
                          ? { label: 'Hop 1', bg: 'var(--warn-soft)', color: 'var(--warn)', border: 'var(--warn-border)' }
                          : { label: `Hop ${item.hop}`, bg: 'var(--surface-subtle)', color: 'var(--text-2)', border: 'var(--border)' };

                  return (
                    <button
                      key={item.id}
                      type="button"
                      data-testid={`impact-row-${item.id}`}
                      onClick={() => onSelectImpactItem(item)}
                      className="flex w-full items-center justify-between gap-2.5 rounded-[9px] px-3 py-2.5 text-left transition-colors cursor-pointer"
                      style={{
                        background: active ? 'var(--danger-soft)' : 'var(--surface)',
                        border: `1px solid ${active ? 'var(--danger)' : 'var(--border)'}`,
                      }}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                          {item.name}
                        </div>
                        <div className="mt-0.5 truncate font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
                          {item.route
                            ? `${item.http_method || 'HTTP'} ${item.route} · ${item.module_name}`
                            : `${item.file_path || item.qualified_name}${item.start_line ? `:${item.start_line}` : ''}`}
                        </div>
                      </div>
                      <span
                        className="shrink-0 rounded-[6px] px-2 py-0.5 font-mono-code text-[10.5px] font-semibold"
                        style={{ background: badgeStyle.bg, color: badgeStyle.color, border: `1px solid ${badgeStyle.border}` }}
                      >
                        {badgeStyle.label}
                      </span>
                    </button>
                  );
                })}
              </div>

              <CodeViewer
                source={source}
                loading={sourceLoading}
                error={sourceError}
                highlightMode="danger"
                annotationsEnabled={annotationsEnabled}
                annotationsLoading={annotationsLoading}
                annotationData={annotationData}
                onToggleAnnotations={onToggleAnnotations}
                maxHeight="260px"
              />
            </>
          ) : (
            <CodeViewer
              source={source}
              loading={sourceLoading}
              error={sourceError}
              highlightMode="danger"
              annotationsEnabled={annotationsEnabled}
              annotationsLoading={annotationsLoading}
              annotationData={annotationData}
              onToggleAnnotations={onToggleAnnotations}
              maxHeight="620px"
            />
          )}
        </div>
      </aside>
    </section>
  );
}

export function ImpactSandboxView(props: ImpactSandboxViewProps) {
  return (
    <ReactFlowProvider>
      <ImpactSandboxInner {...props} />
    </ReactFlowProvider>
  );
}
