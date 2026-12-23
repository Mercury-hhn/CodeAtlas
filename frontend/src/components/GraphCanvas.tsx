import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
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
  ChevronLeft,
  ChevronRight,
  Columns3,
  Copy,
  Cpu,
  Database,
  FlaskConical,
  GitCommitHorizontal,
  Loader2,
  Maximize2,
  Minus,
  Network,
  Plus,
  Radar,
  Send,
  Sparkles,
  X,
} from 'lucide-react';
import type {
  AskSequenceStep,
  AtlasEdge,
  AtlasNode,
  BreadcrumbItem,
  GraphLevel,
  GraphSubView,
  TourItem,
} from '../types/atlas';
import {
  classifySwimlane,
  layoutSwimlanes,
  layoutWithDagre,
  type SwimlaneNodeData,
} from '../utils/layout';
import { SequenceDiagram } from './SequenceDiagram';

interface StudioNodeData extends Record<string, unknown> {
  atlasNode: AtlasNode;
  isSelected: boolean;
  isDimmed: boolean;
  isExternal: boolean;
  isFocus: boolean;
  tourStepNumber?: number;
}

function getRoleMeta(node: AtlasNode): {
  dot: string;
  label: string;
  rightTag: string;
  subtitle: string;
  isTable?: boolean;
  isCache?: boolean;
} {
  const meta = node.metadata || {};
  if (node.level === 'L1_MODULE') {
    const fc = Number(meta.file_count ?? 0);
    const ep = Number(meta.endpoint_count ?? 0);
    return {
      dot: '#1d4ed8',
      label: '业务域模块',
      rightTag: (node.language || 'MIX').toUpperCase(),
      subtitle: ep > 0 ? `${fc} 文件 · ${ep} 个接口` : `${fc} 个源码文件`,
    };
  }
  if (node.level === 'L2_FILE') {
    const isExt = Boolean(meta.is_external);
    const langDot: Record<string, string> = {
      java: '#1d4ed8',
      python: '#059669',
      typescript: '#d97706',
      javascript: '#d97706',
      vue: '#0ea5e9',
    };
    const syms = Number(meta.symbol_count ?? 0);
    return {
      dot: isExt ? '#98a2b3' : langDot[node.language || ''] || '#475467',
      label: isExt ? '外部跨模块依赖' : node.is_test ? '测试文件' : `${(node.language || 'file').toUpperCase()} 文件`,
      rightTag: `${node.loc} 行`,
      subtitle: syms > 0 ? `${syms} 个符号 · ${String(meta.module_name || '')}` : node.file_path || '',
    };
  }
  if (node.kind === 'table') {
    return {
      dot: '#d97706',
      label: 'SQL 数据表',
      rightTag: 'TABLE',
      subtitle: '持久化数据面',
      isTable: true,
    };
  }
  if (node.kind === 'cache') {
    return {
      dot: '#059669',
      label: 'Redis / Lua 缓存锁',
      rightTag: 'REDIS',
      subtitle: '并发与缓存原语',
      isCache: true,
    };
  }
  const isFocus = Boolean(meta.is_focus);
  const route = meta.route ? String(meta.route) : '';
  const httpMethod = meta.http_method ? String(meta.http_method) : '';
  if (node.kind === 'endpoint') {
    return {
      dot: '#1d4ed8',
      label: isFocus ? '接口入口 · 焦点' : '接口入口',
      rightTag: httpMethod || 'HTTP',
      subtitle: route || (node.file_path?.split('/').pop() || ''),
    };
  }
  if (node.is_test) {
    return {
      dot: '#059669',
      label: '测试符号',
      rightTag: node.start_line ? `:${node.start_line}` : 'TEST',
      subtitle: node.file_path?.split('/').pop() || node.qualified_name,
    };
  }
  const kindColors: Record<string, { dot: string; label: string }> = {
    class: { dot: '#1d4ed8', label: '核心类' },
    interface: { dot: '#6366f1', label: '契约接口' },
    function: { dot: '#0ea5e9', label: '函数' },
    method: { dot: '#059669', label: '方法' },
  };
  const info = kindColors[node.kind] || { dot: '#475467', label: node.kind };
  return {
    dot: info.dot,
    label: isFocus ? `${info.label} · 焦点` : info.label,
    rightTag: node.start_line ? `:${node.start_line}` : (node.language || '').toUpperCase(),
    subtitle: String(meta.signature || node.file_path?.split('/').pop() || node.qualified_name),
  };
}

function SwimlaneLaneNode({ data }: NodeProps<Node<SwimlaneNodeData>>) {
  return (
    <div
      className="swimlane-lane-card flex h-full w-full flex-col"
      style={{ width: data.width, height: data.height }}
      data-testid={`swimlane-${data.laneKey}`}
    >
      <div
        className="flex items-center justify-between px-3.5 py-2.5"
        style={{ borderBottom: '1px dashed var(--border)' }}
      >
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-[11.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
            <span className="h-2 w-2 rounded-full" style={{ background: data.accentColor }} />
            <span>{data.label}</span>
          </div>
          <div className="font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
            {data.subtitle}
          </div>
        </div>
        <span
          className="rounded-full px-1.5 py-px font-mono-code text-[10px]"
          style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
        >
          {data.count}
        </span>
      </div>
    </div>
  );
}

function StudioNodeCard({ data }: NodeProps<Node<StudioNodeData>>) {
  const { atlasNode, isSelected, isDimmed, isExternal, isFocus, tourStepNumber } = data;
  const role = getRoleMeta(atlasNode);
  const inDeg = Number(atlasNode.metadata?.in_degree ?? 0);
  const outDeg = Number(atlasNode.metadata?.out_degree ?? 0);
  const showFooter = atlasNode.level === 'L1_MODULE' || isFocus || isSelected;

  const classes = [
    'studio-node',
    'w-[232px]',
    isSelected || isFocus ? 'is-selected' : '',
    isExternal ? 'is-external' : '',
    role.isTable ? 'is-warn' : '',
    role.isCache ? 'is-ok' : '',
    isDimmed ? 'is-dimmed' : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className={classes} data-testid={`graph-node-${atlasNode.id}`} data-node-name={atlasNode.name}>
      <Handle type="target" position={Position.Left} className="studio-handle" />
      <div
        className="flex items-center justify-between gap-1.5 px-2.5 py-1.5 text-[11px]"
        style={{
          borderBottom: '1px solid var(--border)',
          color: 'var(--text-2)',
        }}
      >
        <span className="inline-flex items-center gap-1.5 font-medium truncate">
          {tourStepNumber ? (
            <span
              className="grid h-4 w-4 shrink-0 place-items-center rounded-full font-mono-code text-[10px] font-bold"
              style={{ background: 'var(--accent)', color: '#fff' }}
            >
              {tourStepNumber}
            </span>
          ) : role.isTable ? (
            <Database size={12} style={{ color: role.dot }} className="shrink-0" />
          ) : role.isCache ? (
            <Cpu size={12} style={{ color: role.dot }} className="shrink-0" />
          ) : (
            <span className="h-[7px] w-[7px] shrink-0 rounded-full" style={{ background: role.dot }} />
          )}
          <span className="truncate">{role.label}</span>
        </span>
        <span className="shrink-0 font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
          {role.rightTag}
        </span>
      </div>

      <div className="px-2.5 py-2">
        <div
          title={atlasNode.qualified_name}
          className="truncate text-[12.5px] font-semibold tracking-[-0.015em]"
          style={{ color: 'var(--text-1)' }}
        >
          {atlasNode.name}
        </div>
        <div
          title={role.subtitle}
          className="mt-0.5 truncate font-mono-code text-[10.5px]"
          style={{ color: 'var(--text-3)' }}
        >
          {role.subtitle}
        </div>
      </div>

      {showFooter && (
        <div
          className="flex items-center justify-between rounded-b-[10px] px-2.5 py-1.5 font-mono-code text-[10.5px]"
          style={{
            borderTop: '1px solid var(--border)',
            background: 'var(--surface-subtle)',
            color: 'var(--text-2)',
          }}
        >
          <span>
            入度 {inDeg} · 出度 {outDeg}
          </span>
          <span>{atlasNode.loc > 0 ? `${atlasNode.loc.toLocaleString()} 行` : role.rightTag}</span>
        </div>
      )}
      <Handle type="source" position={Position.Right} className="studio-handle" />
    </div>
  );
}

const NODE_TYPES = {
  studioNode: StudioNodeCard,
  swimlaneLane: SwimlaneLaneNode,
};

interface GraphCanvasProps {
  level: GraphLevel;
  breadcrumbs: BreadcrumbItem[];
  nodes: AtlasNode[];
  edges: AtlasEdge[];
  selectedNodeId: string | null;
  l3Depth: number;
  includeHeuristic: boolean;
  includeTests: boolean;
  hiddenTestCount: number;
  loading: boolean;
  // V0.3 SubView (Topology vs Interactive Sequence Diagram) & Swimlanes
  subView: GraphSubView;
  onChangeSubView: (v: GraphSubView) => void;
  // Tour Walkthrough
  activeTour: TourItem | null;
  tourStepIdx: number;
  onTourStepChange: (nextIdx: number) => void;
  onExitTour: () => void;
  // Ask-the-Atlas GPS
  askActive: boolean;
  askLoading: boolean;
  askQuestion: string;
  askSequence: AskSequenceStep[];
  onSubmitAsk: (question: string) => void;
  onExitAsk: () => void;
  // Callbacks
  onSelectNode: (node: AtlasNode) => void;
  onDrillDownNode: (node: AtlasNode) => void;
  onSelectEdge: (edge: AtlasEdge) => void;
  onJumpToFile?: (path: string, line?: number) => void;
  onChangeLevel: (level: GraphLevel) => void;
  onBreadcrumbClick: (crumb: BreadcrumbItem) => void;
  onChangeDepth: (depth: number) => void;
  onToggleHeuristic: () => void;
  onToggleTests: () => void;
  onOpenImpact: () => void;
  onOpenExport: () => void;
}

function GraphCanvasInner({
  level,
  breadcrumbs,
  nodes: atlasNodes,
  edges: atlasEdges,
  selectedNodeId,
  l3Depth,
  includeHeuristic,
  includeTests,
  hiddenTestCount,
  loading,
  subView,
  onChangeSubView,
  activeTour,
  tourStepIdx,
  onTourStepChange,
  onExitTour,
  askActive,
  askLoading,
  askQuestion,
  askSequence,
  onSubmitAsk,
  onExitAsk,
  onSelectNode,
  onDrillDownNode,
  onSelectEdge,
  onJumpToFile,
  onChangeLevel,
  onBreadcrumbClick,
  onChangeDepth,
  onToggleHeuristic,
  onToggleTests,
  onOpenImpact,
  onOpenExport,
}: GraphCanvasProps) {
  const { fitView, zoomIn, zoomOut, getZoom } = useReactFlow();
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [zoomPct, setZoomPct] = useState(100);
  const [swimlaneEnabled, setSwimlaneEnabled] = useState(true);
  const [askInput, setAskInput] = useState('');
  const askInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'j') {
        e.preventDefault();
        askInputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const tourStepMap = useMemo(() => {
    const m = new Map<string, number>();
    if (!activeTour) return m;
    activeTour.steps.forEach((s) => m.set(s.node_id, s.step));
    return m;
  }, [activeTour]);

  const neighborSet = useMemo(() => {
    if (!hoveredNodeId) return null;
    const set = new Set<string>([hoveredNodeId]);
    for (const e of atlasEdges) {
      if (e.source_id === hoveredNodeId) set.add(e.target_id);
      if (e.target_id === hoveredNodeId) set.add(e.source_id);
    }
    return set;
  }, [hoveredNodeId, atlasEdges]);

  const canUseSwimlanes = useMemo(() => {
    if (level === 'L1' && !activeTour && !askActive) return false;
    const lanes = new Set(atlasNodes.map((n) => classifySwimlane(n)));
    return lanes.size >= 2;
  }, [level, activeTour, askActive, atlasNodes]);

  const isSwimlaneActive = swimlaneEnabled && canUseSwimlanes;

  const { laidOutNodes, flowEdges } = useMemo(() => {
    const rawNodes: Array<Node<StudioNodeData> & { data: { atlasNode: AtlasNode } }> = atlasNodes.map((n) => ({
      id: n.id,
      type: 'studioNode',
      position: { x: 0, y: 0 },
      width: 232,
      height: n.level === 'L1_MODULE' || Boolean(n.metadata?.is_focus) ? 112 : 86,
      data: {
        atlasNode: n,
        isSelected: selectedNodeId === n.id,
        isDimmed: Boolean(neighborSet && !neighborSet.has(n.id)),
        isExternal: Boolean(n.metadata?.is_external),
        isFocus: Boolean(n.metadata?.is_focus),
        tourStepNumber: tourStepMap.get(n.id),
      },
    }));

    const rawEdges: Edge[] = atlasEdges.map((e) => {
      const activeNodeId = hoveredNodeId || selectedNodeId;
      const isConnectedToActive =
        activeNodeId !== null && (e.source_id === activeNodeId || e.target_id === activeNodeId);
      const isHovered =
        hoveredNodeId !== null && (e.source_id === hoveredNodeId || e.target_id === hoveredNodeId);
      const isDimmed = hoveredNodeId !== null && !isHovered;
      const isExact = e.confidence === 'exact';
      const isHeuristic = e.confidence === 'heuristic';

      let stroke = 'var(--edge-default)';
      const isImplicitFramework =
        e.kind === 'PUBLISHES_EVENT' ||
        e.kind === 'ASYNC_DISPATCH' ||
        e.kind === 'AOP_INTERCEPTS' ||
        e.kind === 'OUTBOX_RELAYS' ||
        e.kind === 'SCHEDULES_RECONCILE';
      if (isImplicitFramework) stroke = '#7c3aed';
      else if (e.kind === 'WRITES') stroke = 'var(--warn)';
      else if (e.kind === 'READS') stroke = 'var(--ok)';
      else if (e.kind === 'CALLS_API' || e.kind === 'CALLS_RPC') stroke = 'var(--accent)';
      else if (isHovered || isConnectedToActive || (level === 'L3' && isExact) || activeTour || askActive) {
        stroke = 'var(--edge-active)';
      }

      const showLabel =
        isHovered ||
        isConnectedToActive ||
        atlasEdges.length <= 14 ||
        isImplicitFramework ||
        e.kind === 'CALLS_API' ||
        e.kind === 'CALLS_RPC' ||
        e.kind === 'WRITES';

      const labelParts: string[] = [];
      if (showLabel) {
        if (e.kind === 'PUBLISHES_EVENT') labelParts.push('EVENT');
        else if (e.kind === 'ASYNC_DISPATCH') labelParts.push('@Async');
        else if (e.kind === 'AOP_INTERCEPTS') labelParts.push('@Aspect');
        else if (e.kind === 'OUTBOX_RELAYS') labelParts.push('OUTBOX');
        else if (e.kind === 'SCHEDULES_RECONCILE') labelParts.push('@Scheduled');
        else if (e.kind === 'CALLS_API') labelParts.push('HTTP API');
        else if (e.kind === 'CALLS_RPC') labelParts.push('RPC');
        else if (e.kind === 'WRITES') labelParts.push('WRITES');
        else if (e.kind === 'READS') labelParts.push('READS');
        else if (e.level === 'L1_MODULE' && e.weight > 1) labelParts.push(`${e.weight}`);
        else if (e.evidence_line && e.confidence === 'exact') labelParts.push(`:${e.evidence_line}`);
        else if (e.confidence !== 'exact') labelParts.push(e.confidence);
      }

      return {
        id: e.id,
        source: e.source_id,
        target: e.target_id,
        type: 'default',
        animated: isHovered || Boolean(activeTour) || e.kind === 'CALLS_API',
        label: labelParts.join(' · ') || undefined,
        labelStyle: { fontSize: 10, fontFamily: 'var(--font-mono)', fill: 'var(--text-2)' },
        labelBgStyle: { fill: 'var(--surface)', stroke: 'var(--border)', strokeWidth: 1 },
        labelBgPadding: [6, 2],
        labelBgBorderRadius: 99,
        style: {
          stroke,
          strokeWidth: isHovered ? 2.4 : isConnectedToActive || activeTour ? 2.0 : isExact ? 1.55 : 1.35,
          strokeDasharray: isExact ? undefined : isHeuristic ? '2 4' : '4 4',
          opacity: isDimmed ? 0.14 : isConnectedToActive || level === 'L3' || activeTour || askActive ? 0.95 : 0.58,
        },
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 13,
          height: 13,
          color: stroke,
        },
        data: { atlasEdge: e },
      };
    });

    if (isSwimlaneActive) {
      const { laneNodes, positionedNodes } = layoutSwimlanes(rawNodes, rawEdges);
      return {
        laidOutNodes: [...(laneNodes as unknown as Node[]), ...(positionedNodes as unknown as Node[])],
        flowEdges: rawEdges,
      };
    }

    const positioned = layoutWithDagre(rawNodes, rawEdges, {
      direction: 'LR',
      nodeWidth: 232,
      nodeHeight: level === 'L1' ? 108 : 86,
      ranksep: level === 'L1' ? 92 : 88,
      nodesep: level === 'L1' ? 28 : 26,
    });

    return { laidOutNodes: positioned as unknown as Node[], flowEdges: rawEdges };
  }, [
    atlasNodes,
    atlasEdges,
    selectedNodeId,
    hoveredNodeId,
    neighborSet,
    level,
    tourStepMap,
    activeTour,
    askActive,
    isSwimlaneActive,
  ]);

  const [rfNodes, setRfNodes, onNodesChange] = useNodesState<Node>(laidOutNodes);
  const [rfEdges, setRfEdges, onEdgesChange] = useEdgesState(flowEdges);

  const structureKey = useMemo(
    () =>
      `${level}:${isSwimlaneActive}:${activeTour?.id || ''}:${askActive ? askQuestion : ''}:${atlasNodes.map((n) => n.id).join(',')}`,
    [level, isSwimlaneActive, activeTour?.id, askActive, askQuestion, atlasNodes],
  );

  useEffect(() => {
    setRfNodes(laidOutNodes);
    const timer = window.setTimeout(() => {
      fitView({ padding: 0.16, duration: 220 });
      window.setTimeout(() => setZoomPct(Math.round(getZoom() * 100)), 250);
    }, 80);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structureKey]);

  useEffect(() => {
    setRfNodes((prev) =>
      prev.map((node) =>
        node.type === 'studioNode'
          ? {
              ...node,
              data: {
                ...(node.data as StudioNodeData),
                isSelected: selectedNodeId === node.id,
                isDimmed: Boolean(neighborSet && !neighborSet.has(node.id)),
                tourStepNumber: tourStepMap.get(node.id),
              },
            }
          : node,
      ),
    );
  }, [selectedNodeId, neighborSet, tourStepMap, setRfNodes]);

  useEffect(() => {
    setRfEdges(flowEdges);
  }, [flowEdges, setRfEdges]);

  const handleNodeClick = useCallback(
    (_: React.MouseEvent, node: Node) => {
      if (node.type !== 'studioNode') return;
      onSelectNode((node.data as StudioNodeData).atlasNode);
    },
    [onSelectNode],
  );

  const handleNodeDoubleClick = useCallback(
    (_: React.MouseEvent, node: Node) => {
      if (node.type !== 'studioNode') return;
      onDrillDownNode((node.data as StudioNodeData).atlasNode);
    },
    [onDrillDownNode],
  );

  const handleEdgeClick = useCallback(
    (_: React.MouseEvent, edge: Edge) => {
      const ae = (edge.data as { atlasEdge?: AtlasEdge } | undefined)?.atlasEdge;
      if (ae) onSelectEdge(ae);
    },
    [onSelectEdge],
  );

  const handleAskSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const q = askInput.trim();
    if (!q || askLoading) return;
    onSubmitAsk(q);
    setAskInput('');
  };

  return (
    <main className="relative flex-1 min-w-0 overflow-hidden" style={{ background: 'var(--canvas-bg)' }}>
      {/* Floating Top HUD */}
      <div className="pointer-events-none absolute left-4 right-4 top-3.5 z-20 flex flex-wrap items-center justify-between gap-2">
        {/* Left: Breadcrumbs or Active Mode Pill */}
        <div
          data-testid="breadcrumb-bar"
          className="pointer-events-auto inline-flex items-center gap-1 rounded-[10px] px-2 py-1 text-[12px]"
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--border)',
            boxShadow: 'var(--shadow-sm)',
          }}
        >
          {activeTour ? (
            <div className="inline-flex items-center gap-2 px-1">
              <span className="rounded px-1.5 py-px text-[10.5px] font-semibold" style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}>
                主链路导览
              </span>
              <span className="max-w-[230px] truncate font-semibold" style={{ color: 'var(--text-1)' }}>
                {activeTour.title}
              </span>
              <button
                type="button"
                onClick={onExitTour}
                className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[11px] cursor-pointer"
                style={{ color: 'var(--text-3)', background: 'var(--surface-subtle)' }}
              >
                <X size={11} />
                退出
              </button>
            </div>
          ) : askActive ? (
            <div className="inline-flex items-center gap-2 px-1">
              <span className="rounded px-1.5 py-px text-[10.5px] font-semibold" style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}>
                问图谱子图
              </span>
              <span className="max-w-[230px] truncate font-semibold" style={{ color: 'var(--text-1)' }}>
                {askQuestion}
              </span>
              <button
                type="button"
                onClick={onExitAsk}
                className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[11px] cursor-pointer"
                style={{ color: 'var(--text-3)', background: 'var(--surface-subtle)' }}
              >
                <X size={11} />
                返回常规图谱
              </button>
            </div>
          ) : (
            breadcrumbs.map((b, idx) => {
              const isLast = idx === breadcrumbs.length - 1;
              return (
                <div key={`${b.level}-${b.id || idx}`} className="inline-flex items-center gap-1">
                  {idx > 0 && <span style={{ color: 'var(--text-3)' }}>/</span>}
                  <button
                    type="button"
                    onClick={() => onBreadcrumbClick(b)}
                    className="rounded-[5px] px-1.5 py-0.5 text-[12px] transition-colors cursor-pointer whitespace-nowrap"
                    style={{
                      color: isLast ? 'var(--text-1)' : 'var(--text-2)',
                      fontWeight: isLast ? 650 : 500,
                    }}
                  >
                    {b.label}
                  </button>
                </div>
              );
            })
          )}
        </div>

        {/* Right Controls */}
        <div
          className="pointer-events-auto inline-flex flex-wrap items-center gap-1.5 rounded-[10px] px-2 py-1"
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--border)',
            boxShadow: 'var(--shadow-sm)',
          }}
        >
          {/* V0.3 Topology vs Interactive Sequence Diagram Switch */}
          <div
            className="inline-flex gap-0.5 rounded-[7px] p-0.5"
            style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
          >
            <button
              type="button"
              data-testid="subview-topology-btn"
              onClick={() => onChangeSubView('topology')}
              className="inline-flex items-center gap-1 rounded-[5px] px-2 py-[3px] text-[11.5px] cursor-pointer whitespace-nowrap"
              style={{
                background: subView === 'topology' ? 'var(--surface)' : 'transparent',
                color: subView === 'topology' ? 'var(--accent)' : 'var(--text-2)',
                fontWeight: subView === 'topology' ? 650 : 500,
                boxShadow: subView === 'topology' ? 'var(--shadow-xs)' : 'none',
              }}
            >
              <Network size={11.5} />
              拓扑图
            </button>
            <button
              type="button"
              data-testid="subview-sequence-btn"
              onClick={() => onChangeSubView('sequence')}
              className="inline-flex items-center gap-1 rounded-[5px] px-2 py-[3px] text-[11.5px] cursor-pointer whitespace-nowrap"
              style={{
                background: subView === 'sequence' ? 'var(--surface)' : 'transparent',
                color: subView === 'sequence' ? 'var(--accent)' : 'var(--text-2)',
                fontWeight: subView === 'sequence' ? 650 : 500,
                boxShadow: subView === 'sequence' ? 'var(--shadow-xs)' : 'none',
              }}
            >
              <GitCommitHorizontal size={12} />
              时序图
            </button>
            <button
              type="button"
              data-testid="subview-lineage-btn"
              onClick={() => onChangeSubView('lineage')}
              className="inline-flex items-center gap-1 rounded-[5px] px-2 py-[3px] text-[11.5px] cursor-pointer whitespace-nowrap"
              style={{
                background: subView === 'lineage' ? 'var(--surface)' : 'transparent',
                color: subView === 'lineage' ? 'var(--accent)' : 'var(--text-2)',
                fontWeight: subView === 'lineage' ? 650 : 500,
                boxShadow: subView === 'lineage' ? 'var(--shadow-xs)' : 'none',
              }}
            >
              <Database size={11.5} />
              数据血缘
            </button>
          </div>

          <div
            className="inline-flex gap-0.5 rounded-[7px] p-0.5"
            style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
          >
            {(
              [
                { key: 'L1', label: 'L1' },
                { key: 'L2', label: 'L2' },
                { key: 'L3', label: 'L3' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.key}
                type="button"
                data-testid={`level-btn-${opt.key}`}
                onClick={() => onChangeLevel(opt.key)}
                className="rounded-[5px] px-2 py-[3px] text-[11.5px] transition-all cursor-pointer whitespace-nowrap"
                style={{
                  background: !activeTour && !askActive && level === opt.key ? 'var(--surface)' : 'transparent',
                  color: !activeTour && !askActive && level === opt.key ? 'var(--text-1)' : 'var(--text-2)',
                  fontWeight: !activeTour && !askActive && level === opt.key ? 650 : 500,
                  boxShadow: !activeTour && !askActive && level === opt.key ? 'var(--shadow-xs)' : 'none',
                }}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {subView === 'topology' && canUseSwimlanes && (
            <button
              type="button"
              data-testid="toggle-swimlanes-btn"
              onClick={() => setSwimlaneEnabled((v) => !v)}
              className="inline-flex items-center gap-1 rounded-[6px] px-2 py-1 text-[11px] cursor-pointer whitespace-nowrap"
              style={{
                background: isSwimlaneActive ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                border: `1px solid ${isSwimlaneActive ? 'var(--accent-border)' : 'var(--border)'}`,
                color: isSwimlaneActive ? 'var(--accent)' : 'var(--text-2)',
              }}
              title="按 前端视图 | HTTP 接口 | 核心业务 | SQL/Redis 自动分泳道对齐"
            >
              <Columns3 size={11.5} />
              泳道
            </button>
          )}

          {level === 'L3' && !activeTour && !askActive && (
            <>
              <button
                type="button"
                onClick={() => onChangeDepth(l3Depth === 1 ? 2 : 1)}
                className="rounded-[6px] px-2 py-1 font-mono-code text-[11px] cursor-pointer"
                style={{
                  background: 'var(--surface-subtle)',
                  border: '1px solid var(--border)',
                  color: 'var(--text-2)',
                }}
              >
                {l3Depth}跳
              </button>
              <button
                type="button"
                data-testid="toggle-tests-btn"
                onClick={onToggleTests}
                className="inline-flex items-center gap-1 rounded-[6px] px-2 py-1 text-[11px] cursor-pointer whitespace-nowrap"
                style={{
                  background: includeTests ? 'var(--ok-soft)' : 'var(--surface-subtle)',
                  border: `1px solid ${includeTests ? 'var(--ok-border)' : 'var(--border)'}`,
                  color: includeTests ? 'var(--ok)' : 'var(--text-2)',
                }}
                title="默认隐藏测试符号以聚焦主业务链路，点击可切换显示"
              >
                <FlaskConical size={11} />
                {includeTests ? '含测试' : hiddenTestCount > 0 ? `已隐藏 ${hiddenTestCount} 测试` : '藏测试'}
              </button>
            </>
          )}

          <button
            type="button"
            onClick={onToggleHeuristic}
            className="rounded-[6px] px-2 py-1 text-[11px] cursor-pointer whitespace-nowrap"
            style={{
              background: includeHeuristic ? 'var(--accent-soft)' : 'var(--surface-subtle)',
              border: `1px solid ${includeHeuristic ? 'var(--accent-border)' : 'var(--border)'}`,
              color: includeHeuristic ? 'var(--accent)' : 'var(--text-2)',
            }}
          >
            {includeHeuristic ? '含启发边' : '藏启发边'}
          </button>

          <button
            type="button"
            data-testid="open-export-btn"
            onClick={onOpenExport}
            className="inline-flex h-[26px] items-center gap-1 rounded-[7px] px-2 text-[11.5px] font-medium cursor-pointer whitespace-nowrap"
            style={{
              background: 'var(--surface-subtle)',
              border: '1px solid var(--border)',
              color: 'var(--text-2)',
            }}
            title="导出为 Codex / Cursor / Claude Code 上下文包或 ARCHITECTURE.md"
          >
            <Copy size={12} />
            导出
          </button>

          <button
            type="button"
            data-testid="open-impact-btn"
            onClick={onOpenImpact}
            className="inline-flex h-[26px] items-center gap-1 rounded-[7px] px-2.5 text-[11.5px] font-medium cursor-pointer whitespace-nowrap"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border-strong)',
              color: 'var(--text-1)',
            }}
          >
            <Radar size={12.5} />
            影响面
          </button>
        </div>
      </div>

      {/* Main Canvas: Interactive Sequence Diagram OR React Flow Topology */}
      {subView === 'sequence' ? (
        <SequenceDiagram
          nodes={atlasNodes}
          edges={atlasEdges}
          selectedNodeId={selectedNodeId}
          activeTour={activeTour}
          tourStepIdx={tourStepIdx}
          askSequence={askActive ? askSequence : undefined}
          onSelectNode={onSelectNode}
          onSelectEdge={onSelectEdge}
          onJumpToFile={onJumpToFile}
        />
      ) : (
        <div className="h-full w-full" data-testid="react-flow-canvas">
          <ReactFlow
            nodes={rfNodes}
            edges={rfEdges}
            nodeTypes={NODE_TYPES}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={handleNodeClick}
            onNodeDoubleClick={handleNodeDoubleClick}
            onNodeMouseEnter={(_, node) => {
              if (node.type === 'studioNode') setHoveredNodeId(node.id);
            }}
            onNodeMouseLeave={() => setHoveredNodeId(null)}
            onEdgeClick={handleEdgeClick}
            onMoveEnd={(_, viewport) => setZoomPct(Math.round(viewport.zoom * 100))}
            fitView
            minZoom={0.15}
            maxZoom={2.2}
            nodesConnectable={false}
            proOptions={{ hideAttribution: true }}
          >
            <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} color="var(--canvas-dot)" />
          </ReactFlow>
        </div>
      )}

      {loading && (
        <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center" style={{ background: 'rgba(128,128,128,0.06)' }}>
          <div
            className="rounded-[9px] px-4 py-2 text-[12px] font-medium"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)', color: 'var(--text-2)' }}
          >
            正在计算架构图层布局...
          </div>
        </div>
      )}

      {/* Floating Bottom HUD */}
      <div className="pointer-events-none absolute bottom-3.5 left-4 right-4 z-20 flex items-end justify-between gap-3">
        <div
          className="pointer-events-auto hidden items-center gap-3 rounded-[9px] px-2.5 py-1.5 text-[11px] 2xl:inline-flex"
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--border)',
            boxShadow: 'var(--shadow-xs)',
            color: 'var(--text-2)',
          }}
        >
          <span className="inline-flex items-center gap-1">
            <span className="h-[2px] w-3.5 rounded-full" style={{ background: 'var(--accent)' }} />
            HTTP/RPC
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-[2px] w-3.5 rounded-full" style={{ background: 'var(--warn)' }} />
            WRITES SQL
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-[2px] w-3.5 rounded-full" style={{ background: 'var(--ok)' }} />
            READS/Redis
          </span>
        </div>

        {/* Center Floating Bar: Guided Tour Player OR Ask-the-Atlas GPS */}
        {activeTour ? (
          <div
            data-testid="tour-player-bar"
            className="pointer-events-auto mx-auto flex items-center gap-2.5 rounded-[11px] px-3 py-1.5"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--accent-border)',
              boxShadow: 'var(--shadow-md)',
            }}
          >
            <button
              type="button"
              data-testid="tour-prev-btn"
              disabled={tourStepIdx <= 0}
              onClick={() => onTourStepChange(tourStepIdx - 1)}
              className="inline-flex h-7 items-center gap-1 rounded-[7px] px-2 text-[11.5px] font-medium cursor-pointer disabled:opacity-40"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
            >
              <ChevronLeft size={13} />
              上一步
            </button>

            <div className="px-1 text-center">
              <div className="font-mono-code text-[11px] font-semibold" style={{ color: 'var(--accent)' }}>
                Step {tourStepIdx + 1} / {activeTour.steps.length}
              </div>
              <div className="max-w-[260px] truncate text-[11px]" style={{ color: 'var(--text-2)' }}>
                {activeTour.steps[tourStepIdx]?.title}
              </div>
            </div>

            <button
              type="button"
              data-testid="tour-next-btn"
              disabled={tourStepIdx >= activeTour.steps.length - 1}
              onClick={() => onTourStepChange(tourStepIdx + 1)}
              className="inline-flex h-7 items-center gap-1 rounded-[7px] px-2.5 text-[11.5px] font-semibold cursor-pointer disabled:opacity-40"
              style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
            >
              下一步
              <ChevronRight size={13} />
            </button>
          </div>
        ) : (
          <form
            onSubmit={handleAskSubmit}
            className="pointer-events-auto mx-auto flex w-full max-w-[490px] items-center gap-2 rounded-[11px] px-3 py-1.5"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border-strong)',
              boxShadow: 'var(--shadow-md)',
            }}
          >
            <Sparkles size={14} style={{ color: 'var(--accent)' }} className="shrink-0" />
            <input
              ref={askInputRef}
              data-testid="ask-atlas-input"
              type="text"
              value={askInput}
              onChange={(e) => setAskInput(e.target.value)}
              placeholder="问图谱 GPS：输入业务问题点亮路径，支持右侧多轮追问 (⌘J)"
              className="h-7 flex-1 border-none bg-transparent text-[12px] outline-none"
              style={{ color: 'var(--text-1)' }}
            />
            <button
              type="submit"
              data-testid="ask-atlas-submit"
              disabled={askLoading || askInput.trim().length < 2}
              className="inline-flex h-7 items-center gap-1 rounded-[7px] px-2.5 text-[11.5px] font-semibold cursor-pointer disabled:opacity-45"
              style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
            >
              {askLoading ? <Loader2 size={12} className="animate-spin" /> : <Send size={11.5} />}
              点亮路径
            </button>
          </form>
        )}

        {/* Right Zoom Controls (visible in topology mode) */}
        {subView === 'topology' && (
          <div
            className="pointer-events-auto inline-flex shrink-0 items-center gap-0.5 rounded-[9px] p-[3px] font-mono-code text-[11px]"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border)',
              boxShadow: 'var(--shadow-xs)',
              color: 'var(--text-2)',
            }}
          >
            <button
              type="button"
              title="缩小"
              onClick={() => {
                zoomOut({ duration: 150 });
                window.setTimeout(() => setZoomPct(Math.round(getZoom() * 100)), 180);
              }}
              className="grid h-[26px] w-[26px] place-items-center rounded-[6px] cursor-pointer"
            >
              <Minus size={13} />
            </button>
            <span className="px-1.5">{zoomPct}%</span>
            <button
              type="button"
              title="放大"
              onClick={() => {
                zoomIn({ duration: 150 });
                window.setTimeout(() => setZoomPct(Math.round(getZoom() * 100)), 180);
              }}
              className="grid h-[26px] w-[26px] place-items-center rounded-[6px] cursor-pointer"
            >
              <Plus size={13} />
            </button>
            <button
              type="button"
              data-testid="fit-view-btn"
              title="居中自适应 (Fit View)"
              onClick={() => {
                fitView({ padding: 0.16, duration: 200 });
                window.setTimeout(() => setZoomPct(Math.round(getZoom() * 100)), 220);
              }}
              className="grid h-[26px] w-[26px] place-items-center rounded-[6px] cursor-pointer"
            >
              <Maximize2 size={12.5} />
            </button>
          </div>
        )}
      </div>
    </main>
  );
}

export function GraphCanvas(props: GraphCanvasProps) {
  return (
    <ReactFlowProvider>
      <GraphCanvasInner {...props} />
    </ReactFlowProvider>
  );
}
