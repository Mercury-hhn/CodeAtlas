import { useMemo } from 'react';
import { AlertTriangle, ArrowRight, Cpu, Database, GitCommitHorizontal, Shield } from 'lucide-react';
import type { AskSequenceStep, AtlasEdge, AtlasNode, ErrorBranch, TourItem } from '../types/atlas';
import { classifySwimlane } from '../utils/layout';

interface SequenceDiagramProps {
  nodes: AtlasNode[];
  edges: AtlasEdge[];
  selectedNodeId: string | null;
  activeTour: TourItem | null;
  tourStepIdx: number;
  askSequence?: AskSequenceStep[];
  onSelectNode: (node: AtlasNode) => void;
  onSelectEdge: (edge: AtlasEdge) => void;
  onJumpToFile?: (path: string, line?: number) => void;
}

interface Participant {
  key: string;
  label: string;
  subtitle: string;
  layer: 'frontend' | 'endpoint' | 'service' | 'data';
  accent: string;
  primaryNode: AtlasNode;
}

interface SeqArrow {
  id: string;
  stepNum: number;
  fromIdx: number;
  toIdx: number;
  label: string;
  kind: string;
  line: number | null;
  file: string | null;
  isTransactional: boolean;
  isGuard: boolean;
  isActiveStep: boolean;
  edge: AtlasEdge | null;
  targetNode: AtlasNode | null;
  errorBranch: ErrorBranch | null;
}

const LAYER_META: Record<'frontend' | 'endpoint' | 'service' | 'data', { label: string; color: string; order: number }> = {
  frontend: { label: '前端视图', color: '#0ea5e9', order: 0 },
  endpoint: { label: 'HTTP 接口', color: '#1d4ed8', order: 1 },
  service: { label: '核心业务', color: '#059669', order: 2 },
  data: { label: 'SQL / Redis', color: '#d97706', order: 3 },
};

function participantKeyFor(node: AtlasNode): { key: string; label: string; subtitle: string } {
  if (node.kind === 'table' || node.kind === 'cache') {
    return {
      key: `data:${node.id}`,
      label: node.name,
      subtitle: node.kind === 'table' ? 'SQL TABLE' : 'REDIS / LUA',
    };
  }
  if (node.file_path) {
    const fname = node.file_path.split('/').pop() || node.name;
    const stem = fname.replace(/\.(java|py|ts|tsx|js|jsx|vue)$/i, '');
    return {
      key: `file:${node.file_path}`,
      label: stem,
      subtitle: (node.language || node.kind).toUpperCase(),
    };
  }
  return {
    key: `node:${node.id}`,
    label: node.name.split('(')[0],
    subtitle: node.kind.toUpperCase(),
  };
}

function pickErrorBranch(src: AtlasNode, tgt: AtlasNode): ErrorBranch | null {
  const srcBranches = (src.metadata?.error_branches as ErrorBranch[] | undefined) || [];
  const tgtBranches = (tgt.metadata?.error_branches as ErrorBranch[] | undefined) || [];
  return tgtBranches[0] || srcBranches[0] || null;
}

export function SequenceDiagram({
  nodes,
  edges,
  selectedNodeId,
  activeTour,
  tourStepIdx,
  askSequence,
  onSelectNode,
  onSelectEdge,
  onJumpToFile,
}: SequenceDiagramProps) {
  const { participants, arrows } = useMemo(() => {
    const nodeMap = new Map(nodes.map((n) => [n.id, n]));
    const pMap = new Map<string, Participant>();

    const ensureParticipant = (n: AtlasNode): string => {
      const pk = participantKeyFor(n);
      if (!pMap.has(pk.key)) {
        const layer = classifySwimlane(n);
        pMap.set(pk.key, {
          key: pk.key,
          label: pk.label,
          subtitle: pk.subtitle,
          layer,
          accent: LAYER_META[layer].color,
          primaryNode: n,
        });
      }
      return pk.key;
    };

    const orderedSteps: Array<{
      id: string;
      src: AtlasNode;
      tgt: AtlasNode;
      kind: string;
      label: string;
      line: number | null;
      file: string | null;
      edge: AtlasEdge | null;
      isActiveStep: boolean;
      errorBranch: ErrorBranch | null;
    }> = [];

    if (activeTour && activeTour.steps.length >= 2) {
      for (let i = 0; i < activeTour.steps.length - 1; i++) {
        const s1 = activeTour.steps[i];
        const s2 = activeTour.steps[i + 1];
        const n1 = nodeMap.get(s1.node_id);
        const n2 = nodeMap.get(s2.node_id);
        if (!n1 || !n2) continue;
        const matchedEdge =
          edges.find((e) => e.source_id === n1.id && e.target_id === n2.id) || null;
        const eb =
          s2.error_branches?.[0] ||
          s1.error_branches?.[0] ||
          pickErrorBranch(n1, n2);
        orderedSteps.push({
          id: `tour-seq-${i}`,
          src: n1,
          tgt: n2,
          kind: s2.edge_from_prev || matchedEdge?.kind || 'CALLS',
          label: n2.name.split('(')[0],
          line: matchedEdge?.evidence_line || s1.start_line || null,
          file: matchedEdge?.evidence_file || s1.file_path || null,
          edge: matchedEdge,
          isActiveStep: tourStepIdx === i || tourStepIdx === i + 1,
          errorBranch: eb,
        });
      }
    } else if (askSequence && askSequence.length >= 2) {
      const resolvedNodes = askSequence
        .map((s) => (s.node_id ? nodeMap.get(s.node_id) : null))
        .filter((n): n is AtlasNode => Boolean(n));
      for (let i = 0; i < resolvedNodes.length - 1; i++) {
        const n1 = resolvedNodes[i];
        const n2 = resolvedNodes[i + 1];
        const matchedEdge =
          edges.find((e) => e.source_id === n1.id && e.target_id === n2.id) || null;
        orderedSteps.push({
          id: `ask-seq-${i}`,
          src: n1,
          tgt: n2,
          kind: matchedEdge?.kind || 'CALLS',
          label: n2.name.split('(')[0],
          line: matchedEdge?.evidence_line || n1.start_line || null,
          file: matchedEdge?.evidence_file || n1.file_path || null,
          edge: matchedEdge,
          isActiveStep: selectedNodeId === n1.id || selectedNodeId === n2.id,
          errorBranch: pickErrorBranch(n1, n2),
        });
      }
    }

    if (orderedSteps.length === 0) {
      const validEdges = edges.filter((e) => nodeMap.has(e.source_id) && nodeMap.has(e.target_id));
      const inDeg = new Map<string, number>();
      const outMap = new Map<string, AtlasEdge[]>();
      for (const e of validEdges) {
        inDeg.set(e.target_id, (inDeg.get(e.target_id) || 0) + 1);
        const list = outMap.get(e.source_id) || [];
        list.push(e);
        outMap.set(e.source_id, list);
      }

      const roots = [...nodes].sort((a, b) => {
        const la = LAYER_META[classifySwimlane(a)].order;
        const lb = LAYER_META[classifySwimlane(b)].order;
        if (la !== lb) return la - lb;
        const da = inDeg.get(a.id) || 0;
        const db = inDeg.get(b.id) || 0;
        if (da !== db) return da - db;
        return (b.metadata?.is_focus ? 1 : 0) - (a.metadata?.is_focus ? 1 : 0);
      });

      const visitedEdgeIds = new Set<string>();
      const walk = (nid: string, depth: number) => {
        if (depth > 6 || orderedSteps.length >= 24) return;
        const outs = [...(outMap.get(nid) || [])].sort(
          (a, b) => (a.evidence_line || 999999) - (b.evidence_line || 999999),
        );
        for (const e of outs) {
          if (visitedEdgeIds.has(e.id) || orderedSteps.length >= 24) continue;
          visitedEdgeIds.add(e.id);
          const src = nodeMap.get(e.source_id)!;
          const tgt = nodeMap.get(e.target_id)!;
          orderedSteps.push({
            id: e.id,
            src,
            tgt,
            kind: e.kind,
            label: tgt.name.split('(')[0],
            line: e.evidence_line,
            file: e.evidence_file || src.file_path,
            edge: e,
            isActiveStep: selectedNodeId === src.id || selectedNodeId === tgt.id,
            errorBranch: pickErrorBranch(src, tgt),
          });
          walk(tgt.id, depth + 1);
        }
      };

      for (const r of roots) {
        if (orderedSteps.length >= 24) break;
        walk(r.id, 0);
      }
    }

    const pOrder: string[] = [];
    for (const st of orderedSteps) {
      const k1 = ensureParticipant(st.src);
      const k2 = ensureParticipant(st.tgt);
      if (!pOrder.includes(k1)) pOrder.push(k1);
      if (!pOrder.includes(k2)) pOrder.push(k2);
    }

    const pList = pOrder
      .map((k, idx) => ({ p: pMap.get(k)!, idx }))
      .sort((a, b) => {
        const oa = LAYER_META[a.p.layer].order;
        const ob = LAYER_META[b.p.layer].order;
        if (oa !== ob) return oa - ob;
        return a.idx - b.idx;
      })
      .map((x) => x.p);

    const pIndexMap = new Map(pList.map((p, idx) => [p.key, idx]));

    // Deduplicate identical error_branch line so consecutive steps in the same file don't repeat the exact same alt box
    const seenAltKeys = new Set<string>();
    const seqArrows: SeqArrow[] = orderedSteps.map((st, idx) => {
      const fromKey = participantKeyFor(st.src).key;
      const toKey = participantKeyFor(st.tgt).key;
      const hay = `${st.src.name} ${st.tgt.name} ${st.file || ''}`.toLowerCase();
      const isTx =
        Boolean(st.src.metadata?.is_transactional) ||
        Boolean(st.tgt.metadata?.is_transactional) ||
        st.kind === 'WRITES';
      const isGuard =
        st.tgt.kind === 'cache' ||
        hay.includes('guard') ||
        hay.includes('lock') ||
        hay.includes('rollback') ||
        hay.includes('prededuct');

      let eb = st.errorBranch;
      if (eb) {
        const altK = `${eb.file_path}:${eb.line}`;
        if (seenAltKeys.has(altK)) eb = null;
        else seenAltKeys.add(altK);
      }

      return {
        id: st.id,
        stepNum: idx + 1,
        fromIdx: pIndexMap.get(fromKey) ?? 0,
        toIdx: pIndexMap.get(toKey) ?? 0,
        label: st.label,
        kind: st.kind,
        line: st.line,
        file: st.file,
        isTransactional: isTx,
        isGuard,
        isActiveStep: st.isActiveStep,
        edge: st.edge,
        targetNode: st.tgt,
        errorBranch: eb,
      };
    });

    return { participants: pList, arrows: seqArrows };
  }, [nodes, edges, selectedNodeId, activeTour, tourStepIdx, askSequence]);

  if (participants.length === 0 || arrows.length === 0) {
    return (
      <div
        data-testid="sequence-diagram-empty"
        className="flex h-full w-full flex-col items-center justify-center p-8 text-center"
      >
        <GitCommitHorizontal size={28} style={{ color: 'var(--text-3)' }} />
        <div className="mt-2 text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>
          当前视图暂无可展开的顺序调用链路
        </div>
        <p className="mt-1 max-w-[380px] text-[12px]" style={{ color: 'var(--text-3)' }}>
          请先下钻至 L3 符号链、在左侧开启「主链路导览」，或在底部输入「问图谱 GPS」点亮一条业务路径。
        </p>
      </div>
    );
  }

  const colWidth = 178;
  const sidePad = 24;
  const headerH = 104;
  const rowH = 82; // Extra breathing room for dual-track alt [异常/熔断/回滚兜底] branch tags
  const totalW = Math.max(660, sidePad * 2 + participants.length * colWidth);
  const totalH = headerH + arrows.length * rowH + 64;
  const colCenter = (idx: number) => sidePad + idx * colWidth + colWidth / 2;
  const altBranchCount = arrows.filter((a) => Boolean(a.errorBranch)).length;

  const kindColor = (kind: string) => {
    if (kind === 'WRITES') return '#d97706';
    if (kind === 'READS') return '#059669';
    if (kind === 'CALLS_API' || kind === 'CALLS_RPC') return '#1d4ed8';
    return 'var(--edge-active)';
  };

  return (
    <div
      data-testid="sequence-diagram-view"
      className="studio-dot-grid h-full w-full overflow-auto px-5 pb-24 pt-24"
    >
      <div
        className="relative mx-auto rounded-[14px] p-4"
        style={{
          width: `${totalW}px`,
          minHeight: `${totalH}px`,
          background: 'color-mix(in srgb, var(--surface) 86%, transparent)',
          border: '1px solid var(--border)',
          boxShadow: 'var(--shadow-sm)',
        }}
      >
        {/* Dual-Track Legend Bar */}
        <div
          className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-[8px] px-3 py-1.5 text-[11px]"
          style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
        >
          <div className="flex items-center gap-3.5">
            <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: 'var(--text-2)' }}>
              <span className="h-[2px] w-4 rounded-full" style={{ background: '#1d4ed8' }} />
              正常主调用路径
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: 'var(--ok)' }}>
              <span className="h-[10px] w-3.5 rounded-[3px] border border-dashed" style={{ borderColor: 'var(--ok)' }} />
              并发守卫 / 事务边界
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: 'var(--danger)' }}>
              <span className="h-[10px] w-3.5 rounded-[3px] border border-dashed" style={{ borderColor: 'var(--danger)', background: 'var(--danger-soft)' }} />
              alt [异常 / 熔断 / 回滚兜底] ({altBranchCount} 处)
            </span>
          </div>
          <span className="font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
            点击箭头或兜底标签定位源码
          </span>
        </div>

        {/* Top Participant Headers */}
        <div className="relative z-10 flex" style={{ paddingLeft: sidePad - 16 }}>
          {participants.map((p) => {
            const isSel = selectedNodeId === p.primaryNode.id;
            return (
              <div
                key={p.key}
                style={{ width: `${colWidth}px` }}
                className="flex justify-center px-1.5"
              >
                <button
                  type="button"
                  onClick={() => onSelectNode(p.primaryNode)}
                  className="w-[162px] rounded-[10px] px-2.5 py-2 text-left transition-all cursor-pointer"
                  style={{
                    background: 'var(--surface)',
                    border: `1px solid ${isSel ? 'var(--accent)' : 'var(--border)'}`,
                    boxShadow: isSel ? 'var(--shadow-focus)' : 'var(--shadow-xs)',
                  }}
                >
                  <div className="flex items-center justify-between gap-1 text-[10px]">
                    <span className="inline-flex items-center gap-1 font-medium" style={{ color: p.accent }}>
                      {p.primaryNode.kind === 'table' ? (
                        <Database size={11} />
                      ) : p.primaryNode.kind === 'cache' ? (
                        <Cpu size={11} />
                      ) : (
                        <span className="h-1.5 w-1.5 rounded-full" style={{ background: p.accent }} />
                      )}
                      {LAYER_META[p.layer].label}
                    </span>
                    <span className="font-mono-code text-[9.5px]" style={{ color: 'var(--text-3)' }}>
                      {p.subtitle}
                    </span>
                  </div>
                  <div
                    title={p.label}
                    className="mt-1 truncate text-[12px] font-semibold"
                    style={{ color: 'var(--text-1)' }}
                  >
                    {p.label}
                  </div>
                </button>
              </div>
            );
          })}
        </div>

        {/* SVG Lifelines + Normal/Guard/Alt-Exception Dashed Frames + Chronological Arrows */}
        <svg
          width={totalW - 32}
          height={totalH - 10}
          className="pointer-events-none absolute left-4 top-12"
        >
          <defs>
            <marker id="seq-arrow-blue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d4ed8" />
            </marker>
            <marker id="seq-arrow-amber" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#d97706" />
            </marker>
            <marker id="seq-arrow-green" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#059669" />
            </marker>
            <marker id="seq-arrow-red" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#dc2626" />
            </marker>
          </defs>

          {/* Vertical Lifelines */}
          {participants.map((p, idx) => {
            const cx = colCenter(idx) - 16;
            return (
              <line
                key={`line-${p.key}`}
                x1={cx}
                y1={headerH - 28}
                x2={cx}
                y2={totalH - 28}
                stroke="var(--border-strong)"
                strokeWidth="1.25"
                strokeDasharray="4 4"
              />
            );
          })}

          {arrows.map((a, idx) => {
            const y = headerH + idx * rowH + 22;
            const x1 = colCenter(a.fromIdx) - 16;
            const x2 = colCenter(a.toIdx) - 16;
            const stroke = kindColor(a.kind);
            const markerId =
              a.kind === 'WRITES'
                ? 'url(#seq-arrow-amber)'
                : a.kind === 'READS'
                  ? 'url(#seq-arrow-green)'
                  : 'url(#seq-arrow-blue)';
            const isSelf = a.fromIdx === a.toIdx;
            const minX = Math.min(x1, x2);
            const maxX = Math.max(x1, x2);

            return (
              <g key={`svg-${a.id}`}>
                {/* Dual-Track Frame: Red Dashed alt[异常/兜底] OR Green/Amber Guard/Tx Box */}
                {a.errorBranch ? (
                  <g>
                    <rect
                      x={Math.max(10, minX - 24)}
                      y={y - 26}
                      width={Math.min(totalW - 56, Math.max(230, maxX - minX + 54))}
                      height={66}
                      rx={8}
                      fill="rgba(220, 38, 38, 0.035)"
                      stroke="var(--danger-border)"
                      strokeWidth="1.15"
                      strokeDasharray="4 3"
                    />
                    {/* Red dashed return/fallback track */}
                    <line
                      x1={x2 + (x2 > x1 ? -6 : 6)}
                      y1={y + 24}
                      x2={x1 + (x2 > x1 ? 6 : -6)}
                      y2={y + 24}
                      stroke="#dc2626"
                      strokeWidth="1.25"
                      strokeDasharray="3 3"
                      opacity={0.7}
                      markerEnd={isSelf ? undefined : 'url(#seq-arrow-red)'}
                    />
                  </g>
                ) : (a.isTransactional || a.isGuard) ? (
                  <rect
                    x={Math.max(10, minX - 22)}
                    y={y - 24}
                    width={Math.min(totalW - 56, Math.max(200, maxX - minX + 46))}
                    height={46}
                    rx={8}
                    fill={a.isTransactional ? 'rgba(217, 119, 6, 0.05)' : 'rgba(5, 150, 105, 0.05)'}
                    stroke={a.isTransactional ? 'var(--warn-border)' : 'var(--ok-border)'}
                    strokeWidth="1"
                    strokeDasharray="4 3"
                  />
                ) : null}

                {/* Activation Bar */}
                <rect x={x1 - 3} y={y - 8} width={6} height={16} rx={2} fill={stroke} opacity={0.35} />

                {isSelf ? (
                  <path
                    d={`M ${x1 + 3} ${y - 6} C ${x1 + 58} ${y - 6}, ${x1 + 58} ${y + 12}, ${x1 + 5} ${y + 12}`}
                    fill="none"
                    stroke={stroke}
                    strokeWidth={a.isActiveStep ? 2.4 : 1.75}
                    markerEnd={markerId}
                  />
                ) : (
                  <line
                    x1={x1 + (x2 > x1 ? 5 : -5)}
                    y1={y}
                    x2={x2 + (x2 > x1 ? -6 : 6)}
                    y2={y}
                    stroke={stroke}
                    strokeWidth={a.isActiveStep ? 2.4 : 1.75}
                    strokeDasharray={a.kind === 'CALLS_RPC' ? '5 3' : undefined}
                    markerEnd={markerId}
                  />
                )}
              </g>
            );
          })}
        </svg>

        {/* Interactive Clickable Arrow Labels & Red Alt-Exception Pills */}
        <div className="relative z-10" style={{ marginTop: 18 }}>
          {arrows.map((a, idx) => {
            const x1 = colCenter(a.fromIdx) - 16;
            const x2 = colCenter(a.toIdx) - 16;
            const isSelf = a.fromIdx === a.toIdx;
            const midX = isSelf ? x1 + 60 : (x1 + x2) / 2;
            const topPx = idx * rowH + 6;
            const stroke = kindColor(a.kind);
            const pillW = 198;
            const clampedLeft = Math.max(12, Math.min(totalW - pillW - 36, midX - pillW / 2));

            return (
              <div key={`wrap-${a.id}`}>
                <button
                  type="button"
                  data-testid={`seq-arrow-${a.stepNum}`}
                  onClick={() => {
                    if (a.edge && a.edge.evidence_file) onSelectEdge(a.edge);
                    if (a.targetNode) onSelectNode(a.targetNode);
                  }}
                  style={{
                    position: 'absolute',
                    left: `${clampedLeft}px`,
                    top: `${topPx}px`,
                    width: `${pillW}px`,
                    background: a.isActiveStep ? 'var(--accent-soft)' : 'var(--surface)',
                    border: `1px solid ${a.isActiveStep ? 'var(--accent)' : 'var(--border)'}`,
                    boxShadow: 'var(--shadow-xs)',
                  }}
                  className="flex items-center justify-between gap-1.5 rounded-[7px] px-2 py-1 text-left transition-all cursor-pointer hover:border-[var(--accent)]"
                  title={`点击定位源码：${a.file || ''}${a.line ? `:L${a.line}` : ''}`}
                >
                  <span className="inline-flex min-w-0 items-center gap-1.5">
                    <span
                      className="grid h-4 w-4 shrink-0 place-items-center rounded-full font-mono-code text-[9.5px] font-bold"
                      style={{ background: stroke, color: '#fff' }}
                    >
                      {a.stepNum}
                    </span>
                    <span className="truncate font-mono-code text-[11px] font-semibold" style={{ color: 'var(--text-1)' }}>
                      {a.label}
                    </span>
                  </span>
                  <span className="inline-flex shrink-0 items-center gap-1 font-mono-code text-[9.5px]">
                    {a.isGuard && <Shield size={10} style={{ color: 'var(--ok)' }} />}
                    <span style={{ color: stroke }}>
                      {a.kind === 'CALLS_API' ? 'HTTP' : a.kind === 'CALLS_RPC' ? 'RPC' : a.kind}
                    </span>
                    {a.line ? <span style={{ color: 'var(--text-3)' }}>:{a.line}</span> : <ArrowRight size={9} style={{ color: 'var(--text-3)' }} />}
                  </span>
                </button>

                {/* Red Dual-Track Exception / Rollback / Fallback Alt Branch Pill */}
                {a.errorBranch && (
                  <button
                    type="button"
                    data-testid={`seq-alt-branch-${a.stepNum}`}
                    onClick={() => {
                      if (onJumpToFile) onJumpToFile(a.errorBranch!.file_path, a.errorBranch!.line);
                    }}
                    title={`异常/兜底分支 (${a.errorBranch.file_path}:L${a.errorBranch.line})：${a.errorBranch.snippet}`}
                    style={{
                      position: 'absolute',
                      left: `${clampedLeft}px`,
                      top: `${topPx + 36}px`,
                      maxWidth: '220px',
                      background: 'var(--danger-soft)',
                      border: '1px dashed var(--danger-border)',
                      color: 'var(--danger)',
                    }}
                    className="inline-flex items-center gap-1 rounded-[6px] px-2 py-0.5 text-[10px] font-medium transition-opacity cursor-pointer hover:opacity-90"
                  >
                    <AlertTriangle size={10} className="shrink-0" />
                    <span className="truncate">
                      alt [{a.errorBranch.label}]
                    </span>
                    <span className="shrink-0 font-mono-code text-[9.5px] opacity-80">
                      :L{a.errorBranch.line}
                    </span>
                  </button>
                )}
              </div>
            );
          })}
          <div style={{ height: `${arrows.length * rowH + 40}px` }} />
        </div>
      </div>
    </div>
  );
}
