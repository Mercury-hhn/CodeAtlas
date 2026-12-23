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
import { Cpu, Database, GitBranch, Loader2, Network, Radar, Search } from 'lucide-react';
import type {
  AnnotateResponse,
  AtlasEdge,
  AtlasNode,
  CodeCallLink,
  DataAssetSummary,
  DataLineageResponse,
  SourceFileResponse,
  StateFieldSummary,
  StateMachineResponse,
} from '../types/atlas';
import { layoutDataLineage, type SwimlaneNodeData } from '../utils/layout';
import { CodeViewer } from './CodeViewer';

interface LineageCardData extends Record<string, unknown> {
  atlasNode: AtlasNode;
  isSelected: boolean;
  role: string;
}

function SwimlaneHeaderBox({ data }: NodeProps<Node<SwimlaneNodeData>>) {
  return (
    <div
      className="swimlane-lane-card flex h-full w-full flex-col"
      style={{ width: data.width, height: data.height }}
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

function LineageNodeCard({ data }: NodeProps<Node<LineageCardData>>) {
  const { atlasNode, isSelected, role } = data;
  const isCenter = role === 'center';
  const isWriter = role === 'writer' || role === 'write_entry';
  const accent = isCenter ? 'var(--danger)' : isWriter ? 'var(--warn)' : 'var(--ok)';
  const tagLabel =
    role === 'center'
      ? atlasNode.kind === 'cache'
        ? 'REDIS / LUA'
        : 'SQL TABLE'
      : role === 'writer'
        ? 'WRITES'
        : role === 'write_entry'
          ? '写入入口'
          : role === 'reader'
            ? 'READS'
            : '读取入口';

  return (
    <div
      data-testid={`lineage-node-${atlasNode.id}`}
      className={`studio-node w-[232px] ${isSelected ? 'is-selected' : ''} ${isCenter ? 'is-danger' : ''}`}
    >
      <Handle type="target" position={Position.Left} className="studio-handle" />
      <div
        className="flex items-center justify-between px-2.5 py-1.5 text-[10.5px]"
        style={{ borderBottom: '1px solid var(--border)', color: 'var(--text-2)' }}
      >
        <span className="inline-flex items-center gap-1.5 font-semibold" style={{ color: accent }}>
          {atlasNode.kind === 'table' ? (
            <Database size={11.5} />
          ) : atlasNode.kind === 'cache' ? (
            <Cpu size={11.5} />
          ) : (
            <span className="h-1.5 w-1.5 rounded-full" style={{ background: accent }} />
          )}
          {tagLabel}
        </span>
        <span className="font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
          {atlasNode.start_line ? `:${atlasNode.start_line}` : (atlasNode.language || '').toUpperCase()}
        </span>
      </div>
      <div className="px-2.5 py-2">
        <div
          title={atlasNode.qualified_name}
          className="truncate text-[12.5px] font-semibold"
          style={{ color: 'var(--text-1)' }}
        >
          {atlasNode.name}
        </div>
        <div
          title={atlasNode.file_path || atlasNode.qualified_name}
          className="mt-0.5 truncate font-mono-code text-[10.5px]"
          style={{ color: 'var(--text-3)' }}
        >
          {atlasNode.file_path?.split('/').pop() || (isCenter ? '核心数据资产' : atlasNode.qualified_name)}
        </div>
      </div>
      <Handle type="source" position={Position.Right} className="studio-handle" />
    </div>
  );
}

const LINEAGE_NODE_TYPES = {
  lineageNode: LineageNodeCard,
  swimlaneLane: SwimlaneHeaderBox,
};

interface DataLineageViewProps {
  repoName: string;
  repoRootPath?: string | null;
  assets: DataAssetSummary[];
  assetsLoading: boolean;
  selectedAssetId: string | null;
  lineage: DataLineageResponse | null;
  lineageLoading: boolean;
  // V1.0 Column / State-Machine Lineage
  stateFields: StateFieldSummary[];
  stateFieldsLoading: boolean;
  selectedStateField: string | null;
  stateMachine: StateMachineResponse | null;
  stateMachineLoading: boolean;
  onSelectStateField: (field: string) => void;
  selectedNode: AtlasNode | null;
  onSelectAsset: (assetId: string) => void;
  onSelectNode: (node: AtlasNode) => void;
  onSelectEdge: (edge: AtlasEdge) => void;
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

function DataLineageCanvasInner({
  lineage,
  selectedNodeId,
  onSelectNode,
  onSelectEdge,
  onJumpToGraphNode,
}: {
  lineage: DataLineageResponse | null;
  selectedNodeId: string | null;
  onSelectNode: (n: AtlasNode) => void;
  onSelectEdge: (e: AtlasEdge) => void;
  onJumpToGraphNode: (id: string) => void;
}) {
  const { fitView } = useReactFlow();

  const { flowNodes, flowEdges } = useMemo(() => {
    if (!lineage || !lineage.nodes.length) return { flowNodes: [], flowEdges: [] };
    const cardNodes: Array<Node<LineageCardData> & { data: { atlasNode: AtlasNode } }> = lineage.nodes.map((n) => ({
      id: n.id,
      type: 'lineageNode',
      position: { x: 0, y: 0 },
      width: 232,
      height: 86,
      data: {
        atlasNode: n,
        isSelected: selectedNodeId === n.id,
        role: String(n.metadata?.lineage_role || 'reader'),
      },
    }));
    const { laneNodes, positionedNodes } = layoutDataLineage(cardNodes);

    const edges: Edge[] = lineage.edges.map((e) => {
      const isWrite = e.kind === 'WRITES';
      const isRead = e.kind === 'READS';
      const stroke = isWrite ? '#d97706' : isRead ? '#059669' : '#1d4ed8';
      return {
        id: e.id,
        source: e.source_id,
        target: e.target_id,
        animated: isWrite,
        label: isWrite ? 'WRITES' : isRead ? 'READS' : e.kind,
        labelStyle: { fontSize: 10, fontFamily: 'var(--font-mono)', fill: stroke },
        labelBgStyle: { fill: 'var(--surface)', stroke: 'var(--border)', strokeWidth: 1 },
        labelBgPadding: [5, 2],
        labelBgBorderRadius: 99,
        style: { stroke, strokeWidth: isWrite || isRead ? 2 : 1.5 },
        markerEnd: { type: MarkerType.ArrowClosed, width: 13, height: 13, color: stroke },
        data: { atlasEdge: e },
      };
    });

    return {
      flowNodes: [...(laneNodes as unknown as Node[]), ...(positionedNodes as unknown as Node[])],
      flowEdges: edges,
    };
  }, [lineage, selectedNodeId]);

  const [rfNodes, setRfNodes, onNodesChange] = useNodesState<Node>(flowNodes);
  const [rfEdges, setRfEdges, onEdgesChange] = useEdgesState<Edge>(flowEdges);

  const key = `${lineage?.center?.id || ''}:${lineage?.nodes.length || 0}`;
  useEffect(() => {
    setRfNodes(flowNodes);
    setRfEdges(flowEdges);
    const t = window.setTimeout(() => fitView({ padding: 0.16, duration: 220 }), 80);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  useEffect(() => {
    setRfNodes((prev) =>
      prev.map((n) =>
        n.type === 'lineageNode'
          ? { ...n, data: { ...(n.data as LineageCardData), isSelected: selectedNodeId === n.id } }
          : n,
      ),
    );
  }, [selectedNodeId, setRfNodes]);

  const handleNodeClick = useCallback(
    (_: React.MouseEvent, node: Node) => {
      if (node.type !== 'lineageNode') return;
      onSelectNode((node.data as LineageCardData).atlasNode);
    },
    [onSelectNode],
  );

  const handleNodeDoubleClick = useCallback(
    (_: React.MouseEvent, node: Node) => {
      if (node.type !== 'lineageNode') return;
      onJumpToGraphNode((node.data as LineageCardData).atlasNode.id);
    },
    [onJumpToGraphNode],
  );

  return (
    <ReactFlow
      nodes={rfNodes}
      edges={rfEdges}
      nodeTypes={LINEAGE_NODE_TYPES}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onNodeClick={handleNodeClick}
      onNodeDoubleClick={handleNodeDoubleClick}
      onEdgeClick={(_, edge) => {
        const ae = (edge.data as { atlasEdge?: AtlasEdge } | undefined)?.atlasEdge;
        if (ae) onSelectEdge(ae);
      }}
      fitView
      minZoom={0.2}
      maxZoom={2}
      nodesConnectable={false}
      proOptions={{ hideAttribution: true }}
    >
      <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} color="var(--canvas-dot)" />
    </ReactFlow>
  );
}

export function DataLineageView(props: DataLineageViewProps) {
  const {
    repoName,
    repoRootPath,
    assets,
    assetsLoading,
    selectedAssetId,
    lineage,
    lineageLoading,
    stateFields,
    stateFieldsLoading,
    selectedStateField,
    stateMachine,
    stateMachineLoading,
    onSelectStateField,
    selectedNode,
    onSelectAsset,
    onSelectNode,
    onSelectEdge,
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
  } = props;

  const [mode, setMode] = useState<'table' | 'state'>('table');
  const [dirFilter, setDirFilter] = useState<'all' | 'write' | 'read'>('all');
  const [query, setQuery] = useState('');
  const [kindFilter, setKindFilter] = useState<'all' | 'table' | 'cache'>('all');

  const filteredAssets = useMemo(() => {
    const q = query.trim().toLowerCase();
    return assets.filter((a) => {
      if (kindFilter !== 'all' && a.kind !== kindFilter) return false;
      if (q && !a.name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [assets, query, kindFilter]);

  const filteredStates = useMemo(() => {
    const q = query.trim().toLowerCase();
    return stateFields.filter((sf) => !q || sf.field.toLowerCase().includes(q));
  }, [stateFields, query]);

  // Apply Write/Read direction filter cleanly to either Table Lineage or State-Machine Lineage!
  const displayedLineage = useMemo<DataLineageResponse | null>(() => {
    const baseNodes = mode === 'state' ? stateMachine?.nodes || [] : lineage?.nodes || [];
    const baseEdges = mode === 'state' ? stateMachine?.edges || [] : lineage?.edges || [];
    if (!baseNodes.length) return null;

    const keptNodes = baseNodes.filter((n) => {
      const role = String(n.metadata?.lineage_role || 'reader');
      if (dirFilter === 'write') return role === 'center' || role === 'writer' || role === 'write_entry';
      if (dirFilter === 'read') return role === 'center' || role === 'reader' || role === 'read_entry';
      return true;
    });
    const keptIds = new Set(keptNodes.map((n) => n.id));
    const keptEdges = baseEdges.filter((e) => keptIds.has(e.source_id) && keptIds.has(e.target_id));

    return {
      center:
        mode === 'state'
          ? {
              id: `state-center-${stateMachine?.field || ''}`,
              level: 'L3_SYMBOL',
              kind: 'table',
              name: stateMachine?.field || '状态机字段',
              qualified_name: stateMachine?.field || '',
              parent_id: null,
              file_path: null,
              language: 'state',
              start_line: null,
              end_line: null,
              loc: 0,
              is_test: false,
              metadata: { lineage_role: 'center' },
            }
          : lineage?.center || null,
      nodes: keptNodes,
      edges: keptEdges,
      writers: lineage?.writers || [],
      readers: lineage?.readers || [],
      upstream_endpoints: lineage?.upstream_endpoints || [],
    };
  }, [mode, lineage, stateMachine, dirFilter]);

  return (
    <section className="flex flex-1 min-h-0 overflow-hidden" data-testid="data-lineage-view">
      {/* Left Sidebar: Table/Cache Catalog OR State-Machine Fields Catalog */}
      <aside
        className="flex w-[274px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderRight: '1px solid var(--border)' }}
      >
        <div className="p-3" style={{ borderBottom: '1px solid var(--border)' }}>
          {/* V1.0 Table Lineage vs Column State-Machine Switch */}
          <div
            className="mb-2.5 inline-flex w-full gap-1 rounded-[8px] p-0.5"
            style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
          >
            <button
              type="button"
              data-testid="lineage-mode-table"
              onClick={() => setMode('table')}
              className="flex flex-1 items-center justify-center gap-1 rounded-[6px] py-1 text-[11.5px] font-medium cursor-pointer"
              style={{
                background: mode === 'table' ? 'var(--surface)' : 'transparent',
                color: mode === 'table' ? 'var(--accent)' : 'var(--text-2)',
                boxShadow: mode === 'table' ? 'var(--shadow-xs)' : 'none',
              }}
            >
              <Database size={12} />
              表级血缘
            </button>
            <button
              type="button"
              data-testid="lineage-mode-state"
              onClick={() => setMode('state')}
              className="flex flex-1 items-center justify-center gap-1 rounded-[6px] py-1 text-[11.5px] font-medium cursor-pointer"
              style={{
                background: mode === 'state' ? 'var(--surface)' : 'transparent',
                color: mode === 'state' ? 'var(--accent)' : 'var(--text-2)',
                boxShadow: mode === 'state' ? 'var(--shadow-xs)' : 'none',
              }}
            >
              <GitBranch size={12} />
              状态机 ({stateFields.length})
            </button>
          </div>

          <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>
            {repoName} · {mode === 'table' ? `共发现 ${assets.length} 个数据资产` : `共识别 ${stateFields.length} 个状态机字段`}
          </div>

          <div
            className="mt-2 flex items-center gap-1.5 rounded-[8px] px-2.5 py-1.5"
            style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
          >
            <Search size={13} style={{ color: 'var(--text-3)' }} />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={mode === 'table' ? '筛选 SQL 表名或 Redis 锁...' : '筛选状态字段（如 status）...'}
              className="w-full border-none bg-transparent text-[12px] outline-none"
              style={{ color: 'var(--text-1)' }}
            />
          </div>

          {mode === 'table' && (
            <div className="mt-2 inline-flex w-full gap-1 rounded-[7px] p-0.5" style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}>
              {(
                [
                  { k: 'all', l: `全部 (${assets.length})` },
                  { k: 'table', l: `SQL (${assets.filter((a) => a.kind === 'table').length})` },
                  { k: 'cache', l: `Redis (${assets.filter((a) => a.kind === 'cache').length})` },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.k}
                  type="button"
                  onClick={() => setKindFilter(opt.k)}
                  className="flex-1 rounded-[5px] py-1 text-[11px] font-medium cursor-pointer"
                  style={{
                    background: kindFilter === opt.k ? 'var(--surface)' : 'transparent',
                    color: kindFilter === opt.k ? 'var(--text-1)' : 'var(--text-3)',
                    boxShadow: kindFilter === opt.k ? 'var(--shadow-xs)' : 'none',
                  }}
                >
                  {opt.l}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-2">
          {mode === 'table' ? (
            assetsLoading ? (
              <div className="flex items-center justify-center gap-2 py-10 text-[12px]" style={{ color: 'var(--text-3)' }}>
                <Loader2 size={14} className="animate-spin" />
                正在扫描数据资产...
              </div>
            ) : filteredAssets.length === 0 ? (
              <div className="px-3 py-10 text-center text-[12px]" style={{ color: 'var(--text-3)' }}>
                未发现匹配的 SQL 表或 Redis 键
              </div>
            ) : (
              filteredAssets.map((a) => {
                const active = selectedAssetId === a.id;
                return (
                  <button
                    key={a.id}
                    type="button"
                    data-testid={`data-asset-${a.name}`}
                    onClick={() => onSelectAsset(a.id)}
                    className="mb-1 flex w-full items-center justify-between gap-2 rounded-[8px] px-2.5 py-2 text-left transition-colors cursor-pointer"
                    style={{
                      background: active ? 'var(--accent-soft)' : 'transparent',
                      border: `1px solid ${active ? 'var(--accent-border)' : 'transparent'}`,
                    }}
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      {a.kind === 'table' ? (
                        <Database size={13.5} style={{ color: 'var(--warn)' }} className="shrink-0" />
                      ) : (
                        <Cpu size={13.5} style={{ color: 'var(--ok)' }} className="shrink-0" />
                      )}
                      <span
                        className="truncate font-mono-code text-[12px] font-medium"
                        style={{ color: active ? 'var(--accent)' : 'var(--text-1)' }}
                      >
                        {a.name}
                      </span>
                    </div>
                    <div className="flex shrink-0 items-center gap-1 font-mono-code text-[10px]">
                      <span className="rounded px-1 py-px" style={{ background: 'var(--warn-soft)', color: 'var(--warn)' }}>
                        W:{a.writers_count}
                      </span>
                      <span className="rounded px-1 py-px" style={{ background: 'var(--ok-soft)', color: 'var(--ok)' }}>
                        R:{a.readers_count}
                      </span>
                    </div>
                  </button>
                );
              })
            )
          ) : stateFieldsLoading ? (
            <div className="flex items-center justify-center gap-2 py-10 text-[12px]" style={{ color: 'var(--text-3)' }}>
              <Loader2 size={14} className="animate-spin" />
              正在扫描字段状态机...
            </div>
          ) : filteredStates.length === 0 ? (
            <div className="px-3 py-10 text-center text-[12px]" style={{ color: 'var(--text-3)' }}>
              暂未识别到 status/state 字段流转
            </div>
          ) : (
            filteredStates.map((sf) => {
              const active = selectedStateField === sf.field;
              return (
                <button
                  key={sf.field}
                  type="button"
                  data-testid={`state-field-${sf.field}`}
                  onClick={() => onSelectStateField(sf.field)}
                  className="mb-1.5 w-full rounded-[8px] px-2.5 py-2 text-left transition-colors cursor-pointer"
                  style={{
                    background: active ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                    border: `1px solid ${active ? 'var(--accent-border)' : 'var(--border)'}`,
                  }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono-code text-[12px] font-semibold" style={{ color: active ? 'var(--accent)' : 'var(--text-1)' }}>
                      {sf.field}
                    </span>
                    <span className="shrink-0 font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
                      W:{sf.writers_count} / R:{sf.readers_count}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {sf.states.slice(0, 4).map((sv) => (
                      <span
                        key={sv}
                        className="rounded px-1.5 py-0 font-mono-code text-[9.5px]"
                        style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
                      >
                        {sv}
                      </span>
                    ))}
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      {/* Center: 5-Column Data Lineage OR State-Machine Graph + Direction Filter */}
      <main className="relative flex-1 min-w-0" style={{ background: 'var(--canvas-bg)' }}>
        <div className="pointer-events-none absolute left-4 right-4 top-3.5 z-10 flex flex-wrap items-center justify-between gap-2">
          <div
            className="pointer-events-auto inline-flex items-center gap-2 rounded-[10px] px-3 py-1.5 text-[12px]"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }}
          >
            {mode === 'state' ? (
              <GitBranch size={13.5} style={{ color: 'var(--accent)' }} />
            ) : (
              <Database size={13.5} style={{ color: 'var(--warn)' }} />
            )}
            <span className="font-semibold" style={{ color: 'var(--text-1)' }}>
              {mode === 'state'
                ? `状态机字段：${stateMachine?.field || '请选择左侧字段'}`
                : lineage?.center?.name || '请选择左侧 SQL 表或 Redis 键'}
            </span>
          </div>

          {/* V1.0 Direction Filter: All | Only Writes | Only Reads */}
          <div
            className="pointer-events-auto inline-flex items-center gap-0.5 rounded-[9px] p-0.5 text-[11px]"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)' }}
          >
            {(
              [
                { k: 'all', l: '全部链路' },
                { k: 'write', l: '只看写入 (WRITES)' },
                { k: 'read', l: '只看读取 (READS)' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.k}
                type="button"
                data-testid={`lineage-dir-${opt.k}`}
                onClick={() => setDirFilter(opt.k)}
                className="rounded-[6px] px-2 py-1 font-medium cursor-pointer"
                style={{
                  background: dirFilter === opt.k ? 'var(--accent-soft)' : 'transparent',
                  color: dirFilter === opt.k ? 'var(--accent)' : 'var(--text-2)',
                }}
              >
                {opt.l}
              </button>
            ))}
          </div>
        </div>

        <ReactFlowProvider>
          <DataLineageCanvasInner
            lineage={displayedLineage}
            selectedNodeId={selectedNode?.id || null}
            onSelectNode={onSelectNode}
            onSelectEdge={onSelectEdge}
            onJumpToGraphNode={onJumpToGraphNode}
          />
        </ReactFlowProvider>

        {(lineageLoading || stateMachineLoading) && (
          <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center" style={{ background: 'rgba(128,128,128,0.06)' }}>
            <div className="rounded-[9px] px-4 py-2 text-[12px] font-medium" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
              正在追踪全链路血缘与状态流转...
            </div>
          </div>
        )}
      </main>

      {/* Right Sidebar: Selected Writer/Reader Source Viewer */}
      <aside
        className="flex w-[430px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderLeft: '1px solid var(--border)' }}
      >
        <div
          className="flex h-11 shrink-0 items-center justify-between px-3.5 text-[12.5px] font-semibold"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <span>读写操作源码定位</span>
          {selectedNode && selectedNode.kind !== 'table' && selectedNode.kind !== 'cache' && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => onJumpToGraphNode(selectedNode.id)}
                className="inline-flex items-center gap-1 rounded-[6px] px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
              >
                <Network size={11} />
                L3 图谱
              </button>
              <button
                type="button"
                onClick={() => onAnalyzeImpactNode(selectedNode.id)}
                className="inline-flex items-center gap-1 rounded-[6px] px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                style={{ background: 'var(--accent-soft)', border: '1px solid var(--accent-border)', color: 'var(--accent)' }}
              >
                <Radar size={11} />
                影响面
              </button>
            </div>
          )}
        </div>

        <div className="flex flex-1 flex-col gap-3 overflow-y-auto p-3.5">
          {selectedNode && (
            <div
              className="rounded-[10px] p-3"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-mono-code text-[12.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                  {selectedNode.name}
                </span>
                <span className="shrink-0 rounded px-1.5 py-px font-mono-code text-[10px]" style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-2)' }}>
                  {String(selectedNode.metadata?.lineage_role || selectedNode.kind)}
                </span>
              </div>
              <div className="mt-1 truncate font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
                {selectedNode.file_path || selectedNode.qualified_name}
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
    </section>
  );
}
