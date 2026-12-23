import dagre from 'dagre';
import type { Edge, Node } from '@xyflow/react';
import type { AtlasNode } from '../types/atlas';

export interface LayoutOptions {
  direction?: 'LR' | 'TB';
  nodeWidth?: number;
  nodeHeight?: number;
  ranksep?: number;
  nodesep?: number;
}

export interface SwimlaneNodeData extends Record<string, unknown> {
  laneKey: string;
  label: string;
  subtitle: string;
  count: number;
  accentColor: string;
  width: number;
  height: number;
}

export function layoutWithDagre<T extends Record<string, unknown>>(
  nodes: Node<T>[],
  edges: Edge[],
  options: LayoutOptions = {},
): Node<T>[] {
  if (nodes.length === 0) return [];
  const {
    direction = 'LR',
    nodeWidth = 228,
    nodeHeight = 104,
    ranksep = 96,
    nodesep = 34,
  } = options;

  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({
    rankdir: direction,
    ranksep,
    nodesep,
    marginx: 32,
    marginy: 32,
  });

  const nodeIds = new Set<string>();
  for (const n of nodes) {
    nodeIds.add(n.id);
    const w = (n.width as number | undefined) || nodeWidth;
    const h = (n.height as number | undefined) || nodeHeight;
    g.setNode(n.id, { width: w, height: h });
  }

  for (const e of edges) {
    if (nodeIds.has(e.source) && nodeIds.has(e.target) && e.source !== e.target) {
      g.setEdge(e.source, e.target);
    }
  }

  dagre.layout(g);

  return nodes.map((n) => {
    const pos = g.node(n.id);
    const w = (n.width as number | undefined) || nodeWidth;
    const h = (n.height as number | undefined) || nodeHeight;
    return {
      ...n,
      position: {
        x: Math.round((pos?.x ?? 0) - w / 2),
        y: Math.round((pos?.y ?? 0) - h / 2),
      },
    };
  });
}

/**
 * Architectural Swimlane Classification for L2 / L3 / Tour / Ask graphs:
 *   0: 前端视图层 (Vue / TS / JS UI & API Client)
 *   1: HTTP 接口与网关层 (Endpoints / Controllers / Routers)
 *   2: 核心业务 Service 层 (Services / Guards / Orchestrators / DAO / Classes)
 *   3: SQL 表 & Redis 数据面 (Tables / Redis Locks / Lua)
 */
export function classifySwimlane(node: AtlasNode): 'frontend' | 'endpoint' | 'service' | 'data' {
  if (node.kind === 'table' || node.kind === 'cache' || node.language === 'sql' || node.language === 'redis') {
    return 'data';
  }
  const fp = (node.file_path || '').toLowerCase();
  const nm = (node.name || '').toLowerCase();
  if (
    node.language === 'vue' ||
    node.language === 'typescript' ||
    node.language === 'javascript' ||
    fp.includes('frontend') ||
    fp.includes('/views/') ||
    fp.includes('/components/') ||
    fp.includes('/api/')
  ) {
    if (node.kind !== 'endpoint') return 'frontend';
  }
  if (
    node.kind === 'endpoint' ||
    nm.includes('controller') ||
    fp.includes('/controller/') ||
    fp.includes('router')
  ) {
    return 'endpoint';
  }
  return 'service';
}

const SWIMLANE_DEFS: Array<{
  key: 'frontend' | 'endpoint' | 'service' | 'data';
  label: string;
  subtitle: string;
  accentColor: string;
}> = [
  { key: 'frontend', label: '前端视图与 API 层', subtitle: 'Vue / TS / UI 入口', accentColor: '#0ea5e9' },
  { key: 'endpoint', label: 'HTTP 接口入口层', subtitle: 'Controller / Endpoint', accentColor: '#1d4ed8' },
  { key: 'service', label: '核心业务 Service 层', subtitle: '编排 / 守卫 / DAO', accentColor: '#059669' },
  { key: 'data', label: 'SQL 表 & Redis 层', subtitle: '持久化与并发原语', accentColor: '#d97706' },
];

export function layoutSwimlanes<T extends Record<string, unknown>>(
  studioNodes: Array<Node<T> & { data: { atlasNode: AtlasNode } }>,
  edges: Edge[],
): { laneNodes: Node<SwimlaneNodeData>[]; positionedNodes: Node<T>[] } {
  if (studioNodes.length === 0) {
    return { laneNodes: [], positionedNodes: [] };
  }

  const buckets = new Map<string, Array<Node<T> & { data: { atlasNode: AtlasNode } }>>();
  for (const def of SWIMLANE_DEFS) buckets.set(def.key, []);

  for (const n of studioNodes) {
    const laneKey = classifySwimlane(n.data.atlasNode);
    buckets.get(laneKey)!.push(n);
  }

  // Order within each lane: focus / tour step / degree first so primary path runs straight horizontally
  const outDegree = new Map<string, number>();
  for (const e of edges) {
    outDegree.set(e.source, (outDegree.get(e.source) || 0) + 1);
  }

  const activeDefs = SWIMLANE_DEFS.filter((d) => (buckets.get(d.key)?.length || 0) > 0);
  const colWidth = 286;
  const colGap = 44;
  const headerHeight = 56;
  const cardGapY = 22;
  const paddingX = 26;
  const paddingBottom = 26;

  // Compute max column height so all lanes align harmoniously
  let maxLaneHeight = 280;
  for (const def of activeDefs) {
    const items = buckets.get(def.key)!;
    items.sort((a, b) => {
      const sa = Number((a.data as { tourStepNumber?: number }).tourStepNumber ?? 999);
      const sb = Number((b.data as { tourStepNumber?: number }).tourStepNumber ?? 999);
      if (sa !== sb) return sa - sb;
      const fa = Boolean(a.data.atlasNode.metadata?.is_focus) ? 0 : 1;
      const fb = Boolean(b.data.atlasNode.metadata?.is_focus) ? 0 : 1;
      if (fa !== fb) return fa - fb;
      return (outDegree.get(b.id) || 0) - (outDegree.get(a.id) || 0);
    });
    const colH =
      headerHeight +
      items.reduce((acc, item) => acc + ((item.height as number | undefined) || 96) + cardGapY, 0) +
      paddingBottom;
    maxLaneHeight = Math.max(maxLaneHeight, colH);
  }

  const laneNodes: Node<SwimlaneNodeData>[] = [];
  const positionedNodes: Node<T>[] = [];

  activeDefs.forEach((def, colIdx) => {
    const items = buckets.get(def.key)!;
    const laneX = 24 + colIdx * (colWidth + colGap);
    const laneY = 20;

    laneNodes.push({
      id: `swimlane-${def.key}`,
      type: 'swimlaneLane',
      position: { x: laneX, y: laneY },
      selectable: false,
      draggable: false,
      focusable: false,
      zIndex: -10,
      style: { width: colWidth, height: maxLaneHeight, pointerEvents: 'none' },
      data: {
        laneKey: def.key,
        label: def.label,
        subtitle: def.subtitle,
        count: items.length,
        accentColor: def.accentColor,
        width: colWidth,
        height: maxLaneHeight,
      },
    });

    const totalCardsHeight = items.reduce(
      (acc, item) => acc + ((item.height as number | undefined) || 96) + cardGapY,
      -cardGapY,
    );
    const availableH = maxLaneHeight - headerHeight - paddingBottom;
    let cursorY = laneY + headerHeight + Math.max(8, Math.round((availableH - totalCardsHeight) / 2));

    for (const item of items) {
      const h = (item.height as number | undefined) || 96;
      positionedNodes.push({
        ...item,
        position: {
          x: laneX + paddingX,
          y: cursorY,
        },
      });
      cursorY += h + cardGapY;
    }
  });

  return { laneNodes, positionedNodes };
}

/**
 * 5-Column Data-Centric Lineage Layout:
 *   write_entry -> writer (WRITES) -> center (SQL Table / Redis Lock) -> reader (READS) -> read_entry
 */
const LINEAGE_COL_DEFS: Array<{
  role: string;
  label: string;
  subtitle: string;
  accentColor: string;
}> = [
  { role: 'write_entry', label: '触发写入入口', subtitle: 'HTTP / 上游服务', accentColor: '#1d4ed8' },
  { role: 'writer', label: '数据写入方', subtitle: 'WRITES 写库/写缓存', accentColor: '#d97706' },
  { role: 'center', label: '核心数据资产', subtitle: 'SQL 表 / Redis 锁', accentColor: '#dc2626' },
  { role: 'reader', label: '数据读取方', subtitle: 'READS 查询/消费', accentColor: '#059669' },
  { role: 'read_entry', label: '消费查询入口', subtitle: 'HTTP / 下游展示', accentColor: '#0ea5e9' },
];

export function layoutDataLineage<T extends Record<string, unknown>>(
  nodes: Array<Node<T> & { data: { atlasNode: AtlasNode } }>,
): { laneNodes: Node<SwimlaneNodeData>[]; positionedNodes: Node<T>[] } {
  if (nodes.length === 0) return { laneNodes: [], positionedNodes: [] };

  const buckets = new Map<string, Array<Node<T> & { data: { atlasNode: AtlasNode } }>>();
  for (const def of LINEAGE_COL_DEFS) buckets.set(def.role, []);

  for (const n of nodes) {
    const role = String(n.data.atlasNode.metadata?.lineage_role || 'reader');
    const targetBucket = buckets.get(role) || buckets.get('reader')!;
    targetBucket.push(n);
  }

  const activeDefs = LINEAGE_COL_DEFS.filter((d) => (buckets.get(d.role)?.length || 0) > 0);
  const colWidth = 278;
  const colGap = 44;
  const headerHeight = 54;
  const cardGapY = 20;
  const paddingX = 23;
  const paddingBottom = 24;

  let maxH = 260;
  for (const def of activeDefs) {
    const items = buckets.get(def.role)!;
    const h = headerHeight + items.length * (96 + cardGapY) + paddingBottom;
    maxH = Math.max(maxH, h);
  }

  const laneNodes: Node<SwimlaneNodeData>[] = [];
  const positionedNodes: Node<T>[] = [];

  activeDefs.forEach((def, idx) => {
    const items = buckets.get(def.role)!;
    const laneX = 24 + idx * (colWidth + colGap);
    const laneY = 20;

    laneNodes.push({
      id: `lineage-lane-${def.role}`,
      type: 'swimlaneLane',
      position: { x: laneX, y: laneY },
      selectable: false,
      draggable: false,
      focusable: false,
      zIndex: -10,
      style: { width: colWidth, height: maxH, pointerEvents: 'none' },
      data: {
        laneKey: def.role,
        label: def.label,
        subtitle: def.subtitle,
        count: items.length,
        accentColor: def.accentColor,
        width: colWidth,
        height: maxH,
      },
    });

    const cardsH = items.length * 96 + Math.max(0, items.length - 1) * cardGapY;
    const availH = maxH - headerHeight - paddingBottom;
    let cursorY = laneY + headerHeight + Math.max(8, Math.round((availH - cardsH) / 2));

    for (const item of items) {
      positionedNodes.push({
        ...item,
        position: { x: laneX + paddingX, y: cursorY },
      });
      cursorY += 96 + cardGapY;
    }
  });

  return { laneNodes, positionedNodes };
}

/**
 * Specialized layered layout for Blast Radius Impact Sandbox:
 * Left-to-right flow: Hop 2+ (left) -> Hop 1 (middle) -> Hop 0 Origin (right), Related Tests below.
 */
export function layoutImpactGraph<T extends Record<string, unknown>>(
  nodes: Node<T>[],
): Node<T>[] {
  const byHop = new Map<number, Node<T>[]>();
  const tests: Node<T>[] = [];

  for (const n of nodes) {
    const hop = Number((n.data as { hop?: number }).hop ?? 0);
    const role = String((n.data as { role?: string }).role ?? '');
    if (role === 'test' || hop === -1) {
      tests.push(n);
    } else {
      const bucket = Math.min(3, Math.max(0, hop));
      const list = byHop.get(bucket) || [];
      list.push(n);
      byHop.set(bucket, list);
    }
  }

  const maxHop = Math.max(0, ...Array.from(byHop.keys()));
  const colGap = 290;
  const rowGap = 128;
  const positioned: Node<T>[] = [];

  let maxRows = 1;
  for (const list of byHop.values()) {
    maxRows = Math.max(maxRows, list.length);
  }
  const totalHeight = Math.max(280, maxRows * rowGap);

  for (let h = maxHop; h >= 0; h--) {
    const colIndex = maxHop - h;
    const list = byHop.get(h) || [];
    const colHeight = list.length * rowGap;
    const startY = Math.round((totalHeight - colHeight) / 2);

    list.forEach((n, idx) => {
      positioned.push({
        ...n,
        position: {
          x: 32 + colIndex * colGap,
          y: Math.max(24, startY + idx * rowGap),
        },
      });
    });
  }

  const testY = totalHeight + 36;
  const startTestX = maxHop >= 1 ? 32 + Math.max(0, maxHop - 1) * colGap - 40 : 32;
  tests.forEach((n, idx) => {
    positioned.push({
      ...n,
      position: {
        x: Math.max(32, startTestX + idx * 270),
        y: testY,
      },
    });
  });

  return positioned;
}
