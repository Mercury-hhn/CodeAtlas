import { useMemo, useState } from 'react';
import {
  ArrowDownLeft,
  ArrowUpRight,
  Check,
  Compass,
  FileCheck2,
  GraduationCap,
  Loader2,
  MessageSquarePlus,
  RefreshCw,
  Send,
  Sparkles,
} from 'lucide-react';
import type {
  AnnotateResponse,
  AskState,
  AtlasEdge,
  AtlasNode,
  CodeCallLink,
  EvidenceCitation,
  ExplainState,
  PersonaMode,
  SourceFileResponse,
  TourItem,
} from '../types/atlas';
import { CodeViewer } from './CodeViewer';

interface InspectorPanelProps {
  selectedNode: AtlasNode | null;
  repoRootPath?: string | null;
  allNodes: AtlasNode[];
  allEdges: AtlasEdge[];
  persona: PersonaMode;
  onChangePersona: (p: PersonaMode) => void;
  explain: ExplainState;
  onRefreshExplain: () => void;
  onGrillNode?: (nodeId: string) => void;
  activeTour: TourItem | null;
  tourStepIdx: number;
  askState: AskState;
  onFollowUpAsk: (question: string) => void;
  source: SourceFileResponse | null;
  sourceLoading: boolean;
  sourceError: string | null;
  annotationsEnabled: boolean;
  annotationsLoading: boolean;
  annotationData: AnnotateResponse | null;
  onToggleAnnotations: () => void;
  onTraceCallLink: (link: CodeCallLink) => void;
  onJumpToCitation: (citation: EvidenceCitation) => void;
  onJumpToFile: (path: string, line?: number) => void;
  onSelectNodeById: (nodeId: string) => void;
}

export function InspectorPanel({
  selectedNode,
  repoRootPath,
  allNodes,
  allEdges,
  persona,
  onChangePersona,
  explain,
  onRefreshExplain,
  onGrillNode,
  activeTour,
  tourStepIdx,
  askState,
  onFollowUpAsk,
  source,
  sourceLoading,
  sourceError,
  annotationsEnabled,
  annotationsLoading,
  annotationData,
  onToggleAnnotations,
  onTraceCallLink,
  onJumpToCitation,
  onJumpToFile,
  onSelectNodeById,
}: InspectorPanelProps) {
  const [tab, setTab] = useState<'source' | 'relations' | 'metrics'>('source');
  const [followUpDraft, setFollowUpDraft] = useState('');

  const nodeLookup = useMemo(() => new Map(allNodes.map((n) => [n.id, n])), [allNodes]);

  const relations = useMemo(() => {
    if (!selectedNode) return { incoming: [], outgoing: [] };
    const incoming = allEdges
      .filter((e) => e.target_id === selectedNode.id)
      .map((e) => ({ edge: e, peer: nodeLookup.get(e.source_id) }));
    const outgoing = allEdges
      .filter((e) => e.source_id === selectedNode.id)
      .map((e) => ({ edge: e, peer: nodeLookup.get(e.target_id) }));
    return { incoming, outgoing };
  }, [selectedNode, allEdges, nodeLookup]);

  const totalRelations = relations.incoming.length + relations.outgoing.length;
  const activeTourStep = activeTour?.steps[tourStepIdx] || null;

  const handleFollowUpSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const q = followUpDraft.trim();
    if (q.length < 2 || askState.loading) return;
    onFollowUpAsk(q);
    setFollowUpDraft('');
  };

  return (
    <aside
      data-testid="inspector-panel"
      className="flex w-[432px] shrink-0 flex-col"
      style={{
        background: 'var(--surface)',
        borderLeft: '1px solid var(--border)',
      }}
    >
      {/* Inspector Header Tabs + Persona Toggle */}
      <div
        className="flex h-11 shrink-0 items-center justify-between gap-2 px-3.5"
        style={{ borderBottom: '1px solid var(--border)' }}
      >
        <div className="flex h-full gap-3.5">
          {(
            [
              { key: 'source', label: '源码与解读' },
              { key: 'relations', label: `关系 (${totalRelations})` },
              { key: 'metrics', label: '指标' },
            ] as const
          ).map((t) => {
            const active = tab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => setTab(t.key)}
                className="relative inline-flex h-full items-center text-[12.5px] cursor-pointer whitespace-nowrap"
                style={{
                  color: active ? 'var(--text-1)' : 'var(--text-2)',
                  fontWeight: active ? 600 : 500,
                }}
              >
                {t.label}
                {active && (
                  <span
                    className="absolute bottom-0 left-0 right-0 h-0.5 rounded-t"
                    style={{ background: 'var(--text-1)' }}
                  />
                )}
              </button>
            );
          })}
        </div>

        {/* Dual Persona Switcher */}
        <div className="flex items-center gap-1.5">
          <div
            className="inline-flex rounded-[6px] p-0.5 text-[11px]"
            style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
          >
            <button
              type="button"
              data-testid="persona-beginner"
              onClick={() => onChangePersona('beginner')}
              className="rounded-[4px] px-1.5 py-0.5 font-medium cursor-pointer"
              style={{
                background: persona === 'beginner' ? 'var(--surface)' : 'transparent',
                color: persona === 'beginner' ? 'var(--accent)' : 'var(--text-3)',
              }}
            >
              大白话
            </button>
            <button
              type="button"
              data-testid="persona-engineer"
              onClick={() => onChangePersona('engineer')}
              className="rounded-[4px] px-1.5 py-0.5 font-medium cursor-pointer"
              style={{
                background: persona === 'engineer' ? 'var(--surface)' : 'transparent',
                color: persona === 'engineer' ? 'var(--text-1)' : 'var(--text-3)',
              }}
            >
              工程师
            </button>
          </div>

          {onGrillNode && selectedNode && selectedNode.file_path && selectedNode.level !== 'L1_MODULE' && (
            <button
              type="button"
              data-testid="grill-selected-node-btn"
              onClick={() => onGrillNode(selectedNode.id)}
              title="针对当前节点立即发起 4 层源码级答辩拷打"
              className="inline-flex items-center gap-1 rounded-[6px] px-2 py-0.5 text-[10.5px] font-semibold cursor-pointer"
              style={{
                background: 'var(--accent-soft)',
                color: 'var(--accent)',
                border: '1px solid var(--accent-border)',
              }}
            >
              <GraduationCap size={11.5} />
              拷打
            </button>
          )}

          <span
            className="inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[10.5px] font-medium"
            style={{
              color: 'var(--ok)',
              background: 'var(--ok-soft)',
              border: '1px solid var(--ok-border)',
            }}
          >
            <Check size={10.5} strokeWidth={2.3} />
            已校验
          </span>
        </div>
      </div>

      {/* Body */}
      <div className="flex flex-1 flex-col gap-3.5 overflow-y-auto p-3.5">
        {tab === 'source' && (
          <>
            {/* 1. Guided Tour Step Card when active */}
            {activeTourStep && (
              <div
                data-testid="tour-step-card"
                className="rounded-[10px] px-3.5 py-3"
                style={{
                  background: 'var(--accent-soft)',
                  border: '1px solid var(--accent-border)',
                }}
              >
                <div className="mb-1.5 flex items-center justify-between text-[12px] font-semibold" style={{ color: 'var(--accent)' }}>
                  <span className="inline-flex items-center gap-1.5">
                    <Compass size={13.5} />
                    {activeTourStep.title}
                  </span>
                  <span className="font-mono-code text-[11px]">
                    Step {activeTourStep.step} / {activeTour?.steps.length}
                  </span>
                </div>
                <p className="text-[12.5px] leading-[1.65] [overflow-wrap:anywhere]" style={{ color: 'var(--text-1)' }}>
                  {persona === 'beginner' ? activeTourStep.narrative_beginner : activeTourStep.narrative_engineer}
                </p>
              </div>
            )}

            {/* 2. V0.3 Multi-Turn Ask-the-Atlas GraphRAG Conversation Thread */}
            {askState.active && (
              <div
                data-testid="ask-answer-card"
                className="rounded-[10px] px-3.5 py-3 space-y-2.5"
                style={{
                  background: 'var(--surface-subtle)',
                  border: '1px solid var(--accent-border)',
                }}
              >
                <div className="flex items-center justify-between gap-2 text-[12px] font-semibold">
                  <span className="inline-flex items-center gap-1.5 truncate" style={{ color: 'var(--accent)' }}>
                    <Sparkles size={13.5} />
                    多轮问图谱对话 ({Math.max(1, askState.turns.length)} 轮)
                  </span>
                  <span className="shrink-0 text-[11px] font-normal" style={{ color: 'var(--text-3)' }}>
                    {askState.loading
                      ? '检索并生成中...'
                      : askState.source === 'llm'
                        ? `LLM (${askState.model || '已连接'})`
                        : 'GraphRAG 静态子图'}
                  </span>
                </div>

                {/* Previous turns compact summary */}
                {askState.turns.length > 1 && (
                  <div className="max-h-[120px] space-y-1.5 overflow-y-auto pr-1">
                    {askState.turns.slice(0, -1).map((t, idx) => (
                      <div
                        key={`turn-${idx}`}
                        className="rounded-[7px] px-2.5 py-1.5 text-[11.5px]"
                        style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                      >
                        <div className="font-semibold" style={{ color: 'var(--text-1)' }}>
                          Q{idx + 1}: {t.question}
                        </div>
                        <div className="mt-0.5 line-clamp-2 text-[11px]" style={{ color: 'var(--text-3)' }}>
                          {t.answer}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Current Turn Question & Answer */}
                <div
                  className="rounded-[8px] px-2.5 py-2"
                  style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                >
                  <div className="mb-1 text-[11.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                    Q: {askState.question}
                  </div>
                  {askState.error ? (
                    <p className="text-[12px]" style={{ color: 'var(--danger)' }}>{askState.error}</p>
                  ) : (
                    <p className="whitespace-pre-line text-[12px] leading-[1.65] [overflow-wrap:anywhere]" style={{ color: 'var(--text-2)' }}>
                      {askState.answer || '正在结合锚定子图与源码切片生成解答...'}
                    </p>
                  )}
                </div>

                {/* Clickable Subgraph Node Chips */}
                {askState.nodes.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {askState.nodes.slice(0, 6).map((n) => (
                      <button
                        key={`ask-chip-${n.id}`}
                        type="button"
                        onClick={() => onSelectNodeById(n.id)}
                        className="rounded-[5px] px-1.5 py-0.5 font-mono-code text-[10.5px] cursor-pointer"
                        style={{
                          background: selectedNode?.id === n.id ? 'var(--accent-soft)' : 'var(--surface)',
                          color: selectedNode?.id === n.id ? 'var(--accent)' : 'var(--text-2)',
                          border: `1px solid ${selectedNode?.id === n.id ? 'var(--accent-border)' : 'var(--border)'}`,
                        }}
                      >
                        {n.name.split('(')[0]}
                      </button>
                    ))}
                  </div>
                )}

                {askState.sequence.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
                      执行时序步骤（点击定位源码）
                    </div>
                    {askState.sequence.map((s) => (
                      <button
                        key={`${s.step}-${s.actor}`}
                        type="button"
                        onClick={() => {
                          if (s.node_id) onSelectNodeById(s.node_id);
                          else if (s.file_path) onJumpToFile(s.file_path, s.line || 1);
                        }}
                        className="flex w-full items-baseline gap-2 rounded-[6px] px-2 py-1 text-left text-[11.5px] cursor-pointer"
                        style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                      >
                        <span className="shrink-0 font-mono-code text-[10.5px] font-semibold" style={{ color: 'var(--accent)' }}>
                          {s.step}.
                        </span>
                        <span className="max-w-[170px] shrink-0 truncate font-mono-code font-medium" style={{ color: 'var(--text-1)' }}>
                          {s.actor}
                        </span>
                        <span className="min-w-0 flex-1 truncate text-[11px]" style={{ color: 'var(--text-3)' }}>
                          {s.action}
                        </span>
                      </button>
                    ))}
                  </div>
                )}

                {askState.evidence.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {askState.evidence.map((ev, idx) => (
                      <button
                        key={`ask-ev-${ev.path}:${ev.start_line}:${idx}`}
                        type="button"
                        onClick={() => onJumpToCitation(ev)}
                        className="rounded-[6px] px-2 py-0.5 font-mono-code text-[11px] cursor-pointer"
                        style={{ color: 'var(--accent)', background: 'var(--surface)', border: '1px solid var(--border)' }}
                      >
                        {ev.label}
                      </button>
                    ))}
                  </div>
                )}

                {/* Inline Multi-Turn Follow-up Input */}
                <form
                  onSubmit={handleFollowUpSubmit}
                  className="flex items-center gap-1.5 rounded-[8px] px-2.5 py-1.5"
                  style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)' }}
                >
                  <MessageSquarePlus size={13} style={{ color: 'var(--accent)' }} className="shrink-0" />
                  <input
                    data-testid="ask-followup-input"
                    type="text"
                    value={followUpDraft}
                    onChange={(e) => setFollowUpDraft(e.target.value)}
                    placeholder="基于当前子图继续追问（如：异常超时怎么回滚？）"
                    className="flex-1 border-none bg-transparent text-[11.5px] outline-none"
                    style={{ color: 'var(--text-1)' }}
                  />
                  <button
                    type="submit"
                    data-testid="ask-followup-submit"
                    disabled={askState.loading || followUpDraft.trim().length < 2}
                    className="inline-flex h-6 items-center gap-1 rounded-[6px] px-2 text-[11px] font-semibold cursor-pointer disabled:opacity-40"
                    style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
                  >
                    {askState.loading ? <Loader2 size={11} className="animate-spin" /> : <Send size={10.5} />}
                    追问
                  </button>
                </form>
              </div>
            )}

            {/* 3. Node Explain Card (always available when not in Ask mode) */}
            {!askState.active && (
              <div
                data-testid="explain-card"
                className="rounded-[10px] px-3.5 py-3"
                style={{
                  background: 'var(--surface-subtle)',
                  border: '1px solid var(--border)',
                }}
              >
                <div className="mb-2 flex items-center justify-between gap-2 text-[12px] font-semibold">
                  <span className="truncate" style={{ color: 'var(--text-1)' }}>
                    {explain.title || (selectedNode ? `${selectedNode.name} · 职责摘要` : '节点架构解读')}
                  </span>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <span className="text-[11px] font-normal" style={{ color: 'var(--text-3)' }}>
                      {explain.loading ? (
                        <span className="inline-flex items-center gap-1">
                          <Loader2 size={11} className="animate-spin" />
                          生成中
                        </span>
                      ) : explain.source === 'llm' ? (
                        `LLM (${explain.model || 'SSE'})`
                      ) : (
                        '静态确定性分析'
                      )}
                    </span>
                    {selectedNode && !explain.loading && (
                      <button
                        type="button"
                        title="强制重新生成解读（绕过缓存）"
                        onClick={onRefreshExplain}
                        className="cursor-pointer"
                        style={{ color: 'var(--text-3)' }}
                      >
                        <RefreshCw size={11.5} />
                      </button>
                    )}
                  </div>
                </div>

                {explain.error ? (
                  <p className="text-[12px]" style={{ color: 'var(--danger)' }}>
                    {explain.error}
                  </p>
                ) : (
                  <p
                    className="text-[12.5px] leading-[1.65] [overflow-wrap:anywhere]"
                    style={{ color: 'var(--text-2)' }}
                  >
                    {explain.summary || '在左侧或画布中点选任意模块、文件或符号，实时生成带行号校验的架构职责摘要。'}
                  </p>
                )}

                {explain.roleTags.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {explain.roleTags.map((tag) => (
                      <span
                        key={tag}
                        className="rounded-[5px] px-1.5 py-px font-mono-code text-[10.5px]"
                        style={{
                          background: 'var(--surface)',
                          border: '1px solid var(--border)',
                          color: 'var(--text-2)',
                        }}
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                )}

                {explain.evidence.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {explain.evidence.map((ev, idx) => (
                      <button
                        key={`${ev.path}:${ev.start_line}:${ev.end_line}:${idx}`}
                        type="button"
                        onClick={() => onJumpToCitation(ev)}
                        className="inline-flex items-center gap-1 rounded-[6px] px-2 py-0.5 font-mono-code text-[11px] transition-colors cursor-pointer"
                        style={{
                          color: 'var(--accent)',
                          background: 'var(--surface)',
                          border: '1px solid var(--border)',
                        }}
                      >
                        {ev.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Source Code Panel + Click-to-Trace + IDE Deep Link + AI Virtual Annotations */}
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
            />

            {/* Related Tests Card */}
            <div
              className="rounded-[10px] px-3.5 py-3"
              style={{
                background: 'var(--surface-subtle)',
                border: '1px solid var(--border)',
              }}
            >
              <div className="mb-2 flex items-center justify-between text-[12px] font-semibold">
                <span style={{ color: 'var(--text-1)' }}>关联测试文件</span>
                <span className="font-mono-code text-[11px]" style={{ color: 'var(--ok)' }}>
                  {explain.relatedTests.length} 个命中
                </span>
              </div>
              {explain.relatedTests.length === 0 ? (
                <div className="text-[12px]" style={{ color: 'var(--text-3)' }}>
                  当前节点暂未命中直接关联的测试文件
                </div>
              ) : (
                <div className="flex flex-col gap-1.5">
                  {explain.relatedTests.map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => t.file_path && onJumpToFile(t.file_path, 1)}
                      className="flex items-center gap-1.5 text-left font-mono-code text-[11.5px] cursor-pointer hover:underline"
                      style={{ color: 'var(--text-2)' }}
                    >
                      <FileCheck2 size={13} style={{ color: 'var(--ok)' }} className="shrink-0" />
                      <span className="truncate">{t.file_path || t.name}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </>
        )}

        {tab === 'relations' && (
          <div className="flex flex-col gap-3.5">
            <div
              className="rounded-[10px] p-3"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
            >
              <div className="mb-2 flex items-center justify-between text-[12px] font-semibold">
                <span className="inline-flex items-center gap-1.5">
                  <ArrowDownLeft size={13.5} style={{ color: 'var(--accent)' }} />
                  上游调用方 ({relations.incoming.length})
                </span>
              </div>
              {relations.incoming.length === 0 ? (
                <div className="text-[12px]" style={{ color: 'var(--text-3)' }}>
                  当前画布中无上游连入边
                </div>
              ) : (
                <div className="flex flex-col gap-1.5">
                  {relations.incoming.map(({ edge, peer }) => (
                    <button
                      key={edge.id}
                      type="button"
                      onClick={() => {
                        if (edge.evidence_file) {
                          onJumpToFile(edge.evidence_file, edge.evidence_line || 1);
                          setTab('source');
                        } else if (peer) {
                          onSelectNodeById(peer.id);
                        }
                      }}
                      className="flex items-center justify-between gap-2 rounded-[7px] px-2.5 py-1.5 text-left cursor-pointer"
                      style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                    >
                      <div className="min-w-0">
                        <div className="truncate text-[12px] font-medium" style={{ color: 'var(--text-1)' }}>
                          {peer?.name || edge.source_id}
                        </div>
                        <div className="truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                          {edge.evidence_file ? `${edge.evidence_file}:${edge.evidence_line || 1}` : edge.kind}
                        </div>
                      </div>
                      <span
                        className="shrink-0 rounded px-1.5 py-px font-mono-code text-[10px]"
                        style={{
                          background: edge.confidence === 'exact' ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                          color: edge.confidence === 'exact' ? 'var(--accent)' : 'var(--text-2)',
                          border: '1px solid var(--border)',
                        }}
                      >
                        {edge.kind} · {edge.confidence}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div
              className="rounded-[10px] p-3"
              style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
            >
              <div className="mb-2 flex items-center justify-between text-[12px] font-semibold">
                <span className="inline-flex items-center gap-1.5">
                  <ArrowUpRight size={13.5} style={{ color: 'var(--ok)' }} />
                  下游依赖与数据面 ({relations.outgoing.length})
                </span>
              </div>
              {relations.outgoing.length === 0 ? (
                <div className="text-[12px]" style={{ color: 'var(--text-3)' }}>
                  当前画布中无下游连出边
                </div>
              ) : (
                <div className="flex flex-col gap-1.5">
                  {relations.outgoing.map(({ edge, peer }) => (
                    <button
                      key={edge.id}
                      type="button"
                      onClick={() => {
                        if (edge.evidence_file) {
                          onJumpToFile(edge.evidence_file, edge.evidence_line || 1);
                          setTab('source');
                        } else if (peer) {
                          onSelectNodeById(peer.id);
                        }
                      }}
                      className="flex items-center justify-between gap-2 rounded-[7px] px-2.5 py-1.5 text-left cursor-pointer"
                      style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                    >
                      <div className="min-w-0">
                        <div className="truncate text-[12px] font-medium" style={{ color: 'var(--text-1)' }}>
                          {peer?.name || edge.target_id}
                        </div>
                        <div className="truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                          {edge.evidence_file ? `${edge.evidence_file}:${edge.evidence_line || 1}` : edge.kind}
                        </div>
                      </div>
                      <span
                        className="shrink-0 rounded px-1.5 py-px font-mono-code text-[10px]"
                        style={{
                          background: edge.kind === 'WRITES' ? 'var(--warn-soft)' : 'var(--surface-subtle)',
                          color: edge.kind === 'WRITES' ? 'var(--warn)' : 'var(--text-2)',
                          border: '1px solid var(--border)',
                        }}
                      >
                        {edge.kind} · {edge.confidence}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {tab === 'metrics' && (
          <div className="flex flex-col gap-3">
            <div className="grid grid-cols-2 gap-2.5">
              {[
                { label: '入度 (Fan-in)', val: String(selectedNode?.metadata?.in_degree ?? 0) },
                { label: '出度 (Fan-out)', val: String(selectedNode?.metadata?.out_degree ?? 0) },
                { label: '代码行数 (LOC)', val: String(selectedNode?.loc ?? 0) },
                { label: '语言 / 类型', val: `${selectedNode?.language || '-'} / ${selectedNode?.kind || '-'}` },
              ].map((m) => (
                <div
                  key={m.label}
                  className="rounded-[9px] px-3 py-2.5"
                  style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                >
                  <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                    {m.label}
                  </div>
                  <div className="mt-0.5 font-mono-code text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>
                    {m.val}
                  </div>
                </div>
              ))}
            </div>

            {explain.risks.length > 0 && (
              <div
                className="rounded-[10px] p-3"
                style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
              >
                <div className="mb-1.5 text-[12px] font-semibold">静态风险与改动提示</div>
                <ul className="list-disc space-y-1 pl-4 text-[12px]" style={{ color: 'var(--text-2)' }}>
                  {explain.risks.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </div>
            )}

            {explain.mermaid && (
              <div
                className="rounded-[10px] p-3"
                style={{ background: 'var(--code-bg)', border: '1px solid var(--border)' }}
              >
                <div className="mb-1.5 text-[11.5px] font-semibold" style={{ color: 'var(--text-2)' }}>
                  Mermaid 调用拓扑源码
                </div>
                <pre className="overflow-x-auto font-mono-code text-[11px]" style={{ color: 'var(--text-2)' }}>
                  {explain.mermaid}
                </pre>
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
