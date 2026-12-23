import { useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  FileText,
  GraduationCap,
  Loader2,
  Send,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import type {
  AnnotateResponse,
  CodeCallLink,
  DrillEvaluation,
  DrillHistoryResponse,
  DrillTopic,
  SourceFileResponse,
  StarScriptResponse,
} from '../types/atlas';
import { CodeViewer } from './CodeViewer';

interface InterviewDrillViewProps {
  repoName: string;
  repoRootPath?: string | null;
  topics: DrillTopic[];
  loading: boolean;
  selectedTopicId: string | null;
  activeRoundLevel: number;
  evaluating: boolean;
  evaluations: Record<string, DrillEvaluation>;
  history: DrillHistoryResponse | null;
  starScript: StarScriptResponse | null;
  starLoading: boolean;
  onGenerateStarScript: (topicId: string) => void;
  onCloseStarScript: () => void;
  onSelectTopic: (topic: DrillTopic) => void;
  onSelectRound: (topic: DrillTopic, roundLevel: number) => void;
  onSubmitAnswer: (topicId: string, roundLevel: number, answer: string) => void;
  source: SourceFileResponse | null;
  sourceLoading: boolean;
  sourceError: string | null;
  annotationsEnabled: boolean;
  annotationsLoading: boolean;
  annotationData: AnnotateResponse | null;
  onToggleAnnotations: () => void;
  onTraceCallLink: (link: CodeCallLink) => void;
}

export function InterviewDrillView({
  repoName,
  repoRootPath,
  topics,
  loading,
  selectedTopicId,
  activeRoundLevel,
  evaluating,
  evaluations,
  history,
  starScript,
  starLoading,
  onGenerateStarScript,
  onCloseStarScript,
  onSelectTopic,
  onSelectRound,
  onSubmitAnswer,
  source,
  sourceLoading,
  sourceError,
  annotationsEnabled,
  annotationsLoading,
  annotationData,
  onToggleAnnotations,
  onTraceCallLink,
}: InterviewDrillViewProps) {
  const [draft, setDraft] = useState('');
  const [showRef, setShowRef] = useState(false);
  const [copiedStar, setCopiedStar] = useState(false);

  const activeTopic = useMemo(
    () => topics.find((t) => t.id === selectedTopicId) || topics[0] || null,
    [topics, selectedTopicId],
  );
  const activeRound = useMemo(
    () => activeTopic?.rounds.find((r) => r.level === activeRoundLevel) || activeTopic?.rounds[0] || null,
    [activeTopic, activeRoundLevel],
  );

  const evalKey = activeTopic && activeRound ? `${activeTopic.id}:${activeRound.level}` : '';
  const currentEval = evalKey ? evaluations[evalKey] || null : null;

  useEffect(() => {
    setShowRef(false);
    setDraft('');
  }, [activeTopic?.id, activeRound?.level]);

  // Aggregate live 3-dimension mastery across all evaluated rounds
  const mastery = useMemo(() => {
    const vals = Object.values(evaluations);
    if (!vals.length) {
      return { architecture: 0, exception_handling: 0, code_grounding: 0, completed: 0 };
    }
    const avg = (k: 'architecture' | 'exception_handling' | 'code_grounding') =>
      Math.round(vals.reduce((acc, v) => acc + v.dimensions[k], 0) / vals.length);
    return {
      architecture: avg('architecture'),
      exception_handling: avg('exception_handling'),
      code_grounding: avg('code_grounding'),
      completed: vals.filter((v) => v.passed).length,
    };
  }, [evaluations]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTopic || !activeRound || draft.trim().length < 4 || evaluating) return;
    onSubmitAnswer(activeTopic.id, activeRound.level, draft.trim());
  };

  return (
    <section className="flex flex-1 min-h-0 overflow-hidden" data-testid="interview-drill-view">
      {/* Left Sidebar: Anchored Topics + Live 3-Dimension Mastery */}
      <aside
        className="flex w-[274px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderRight: '1px solid var(--border)' }}
      >
        <div className="p-3.5" style={{ borderBottom: '1px solid var(--border)' }}>
          <div className="flex items-center gap-1.5 text-[12.5px] font-semibold">
            <GraduationCap size={14.5} style={{ color: 'var(--accent)' }} />
            源码级面试 / 答辩深挖自测
          </div>
          <div className="mt-0.5 text-[11px]" style={{ color: 'var(--text-3)' }}>
            {repoName} · 真实源码行号锚定 4 层追问
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-2.5">
          <div className="px-1.5 pb-1.5 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
            已锚定核心亮点主题 ({topics.length})
          </div>

          {loading ? (
            <div className="flex items-center justify-center gap-2 py-8 text-[12px]" style={{ color: 'var(--text-3)' }}>
              <Loader2 size={14} className="animate-spin" />
              正在挖掘源码核心深挖题...
            </div>
          ) : (
            <div className="space-y-1.5">
              {topics.map((t) => {
                const isSel = activeTopic?.id === t.id;
                const passedCount = t.rounds.filter((r) => evaluations[`${t.id}:${r.level}`]?.passed).length;
                return (
                  <button
                    key={t.id}
                    type="button"
                    data-testid={`drill-topic-${t.id}`}
                    onClick={() => onSelectTopic(t)}
                    className="w-full rounded-[9px] p-2.5 text-left transition-all cursor-pointer"
                    style={{
                      background: isSel ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                      border: `1px solid ${isSel ? 'var(--accent-border)' : 'var(--border)'}`,
                    }}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span
                        className="text-[12px] font-semibold leading-snug"
                        style={{ color: isSel ? 'var(--accent)' : 'var(--text-1)' }}
                      >
                        {t.title}
                      </span>
                      <span className="shrink-0 font-mono-code text-[10px]" style={{ color: passedCount > 0 ? 'var(--ok)' : 'var(--text-3)' }}>
                        {passedCount}/4
                      </span>
                    </div>
                    <div className="mt-1 truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                      {t.file_path.split('/').pop()}:L{t.start_line}
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {/* 3-Dimension Live Mastery Card */}
          <div
            className="mt-4 rounded-[10px] p-3"
            style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
          >
            <div className="mb-2 flex items-center justify-between text-[11.5px] font-semibold">
              <span style={{ color: 'var(--text-1)' }}>实时答辩掌握度</span>
              <span className="font-mono-code text-[10.5px]" style={{ color: 'var(--accent)' }}>
                已通关 {mastery.completed} 关
              </span>
            </div>
            {(
              [
                { label: '架构边界表述', val: mastery.architecture, color: '#1d4ed8' },
                { label: '异常回滚与补偿', val: mastery.exception_handling, color: '#d97706' },
                { label: '源码行级举证', val: mastery.code_grounding, color: '#059669' },
              ] as const
            ).map((m) => (
              <div key={m.label} className="mb-2 last:mb-0">
                <div className="mb-1 flex justify-between text-[11px]">
                  <span style={{ color: 'var(--text-2)' }}>{m.label}</span>
                  <span className="font-mono-code font-semibold" style={{ color: 'var(--text-1)' }}>
                    {m.val > 0 ? `${m.val}%` : '待评估'}
                  </span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full" style={{ background: 'var(--surface-hover)' }}>
                  <div
                    className="h-full rounded-full transition-all duration-300"
                    style={{ width: `${m.val}%`, background: m.color }}
                  />
                </div>
              </div>
            ))}
          </div>
          {/* Persisted SQLite Weaknesses Review Card */}
          {history && history.weaknesses.length > 0 && (
            <div
              className="mt-3 rounded-[10px] p-3"
              style={{ background: 'var(--warn-soft)', border: '1px solid var(--warn-border)' }}
            >
              <div className="mb-1.5 flex items-center justify-between text-[11px] font-semibold" style={{ color: 'var(--warn)' }}>
                <span>薄弱点复盘（已持久化 SQLite）</span>
                <span className="font-mono-code">{history.total_attempts} 次作答</span>
              </div>
              <div className="space-y-1">
                {history.weaknesses.slice(0, 3).map((w, idx) => (
                  <div key={idx} className="truncate text-[10.5px]" style={{ color: 'var(--text-2)' }}>
                    • {w.symbol_name.split('(')[0]} L{w.round_level} ({w.overall_score}分)
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Center Column: 4-Level Progressive Drill Tree + Anchored Source Code */}
      <main className="studio-dot-grid flex-1 overflow-y-auto p-5">
        {!activeTopic || !activeRound ? (
          <div className="flex h-full items-center justify-center text-[13px]" style={{ color: 'var(--text-3)' }}>
            请从左侧选择一个源码亮点主题开始深挖自测
          </div>
        ) : (
          <div className="mx-auto max-w-[780px] space-y-4">
            {/* 4-Level Horizontal/Grid Progressive Drill Tree */}
            <div
              className="rounded-[12px] p-4"
              style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }}
            >
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-[14px] font-bold" style={{ color: 'var(--text-1)' }}>
                    {activeTopic.title}
                  </div>
                  <div className="font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
                    四层递进追问树 · 锚定符号 {activeTopic.symbol_name}（图谱/百科任意节点均可一键发起拷打）
                  </div>
                </div>
                <button
                  type="button"
                  data-testid="generate-star-script-btn"
                  disabled={starLoading}
                  onClick={() => onGenerateStarScript(activeTopic.id)}
                  className="inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 text-[11.5px] font-semibold cursor-pointer"
                  style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
                >
                  {starLoading ? <Loader2 size={12.5} className="animate-spin" /> : <FileText size={12.5} />}
                  导出 STAR 答辩讲稿
                </button>
              </div>

              {/* STAR Defense Script & Resume Bullets Panel */}
              {starScript && (
                <div
                  data-testid="star-script-panel"
                  className="mb-3.5 rounded-[10px] p-3.5"
                  style={{ background: 'var(--accent-soft)', border: '1px solid var(--accent-border)' }}
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-[12.5px] font-bold" style={{ color: 'var(--accent)' }}>
                      STAR 项目答辩讲稿 & 简历亮点（带精确源码行号）
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={async () => {
                          const full = `${starScript.markdown}\n\n## 简历技术亮点\n${starScript.resume_bullets.map((b) => `- ${b}`).join('\n')}`;
                          await navigator.clipboard.writeText(full).catch(() => {});
                          setCopiedStar(true);
                          window.setTimeout(() => setCopiedStar(false), 1800);
                        }}
                        className="inline-flex items-center gap-1 rounded-[6px] px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                        style={{ background: 'var(--accent)', color: '#fff' }}
                      >
                        {copiedStar ? <Check size={11.5} /> : <Copy size={11.5} />}
                        {copiedStar ? '已复制' : '一键复制'}
                      </button>
                      <button
                        type="button"
                        onClick={onCloseStarScript}
                        className="grid h-6 w-6 place-items-center rounded cursor-pointer"
                        style={{ color: 'var(--text-2)' }}
                      >
                        <X size={13} />
                      </button>
                    </div>
                  </div>
                  <div className="mb-2 space-y-1">
                    {starScript.resume_bullets.map((b, i) => (
                      <div key={i} className="rounded-[6px] px-2.5 py-1 text-[11.5px]" style={{ background: 'var(--surface)', color: 'var(--text-1)' }}>
                        • {b}
                      </div>
                    ))}
                  </div>
                  <pre
                    className="max-h-[190px] overflow-auto rounded-[8px] p-2.5 font-mono-code text-[11px] leading-[1.55] whitespace-pre-wrap"
                    style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
                  >
                    {starScript.markdown}
                  </pre>
                </div>
              )}

              <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
                {activeTopic.rounds.map((r) => {
                  const isCurrent = activeRound.level === r.level;
                  const rEval = evaluations[`${activeTopic.id}:${r.level}`];
                  return (
                    <button
                      key={r.level}
                      type="button"
                      data-testid={`drill-round-L${r.level}`}
                      onClick={() => onSelectRound(activeTopic, r.level)}
                      className="flex flex-col justify-between rounded-[10px] p-3 text-left transition-all cursor-pointer"
                      style={{
                        background: isCurrent ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                        border: `1px solid ${
                          isCurrent
                            ? 'var(--accent)'
                            : rEval?.passed
                              ? 'var(--ok-border)'
                              : 'var(--border)'
                        }`,
                        boxShadow: isCurrent ? 'var(--shadow-focus)' : 'none',
                      }}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span
                          className="rounded px-1.5 py-px font-mono-code text-[10px] font-bold"
                          style={{
                            background: isCurrent ? 'var(--accent)' : 'var(--surface)',
                            color: isCurrent ? '#fff' : 'var(--text-2)',
                            border: isCurrent ? 'none' : '1px solid var(--border)',
                          }}
                        >
                          {r.stage}
                        </span>
                        {rEval && (
                          <span
                            className="inline-flex items-center gap-0.5 font-mono-code text-[10.5px] font-semibold"
                            style={{ color: rEval.passed ? 'var(--ok)' : 'var(--warn)' }}
                          >
                            {rEval.passed && <CheckCircle2 size={11} />}
                            {rEval.overall_score}
                          </span>
                        )}
                      </div>
                      <div className="mt-2 line-clamp-2 text-[11.5px] font-medium leading-snug" style={{ color: 'var(--text-1)' }}>
                        {r.title}
                      </div>
                      <div className="mt-1.5 font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
                        L{r.anchor_start}–L{r.anchor_end}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Anchored Source Code Evidence Card */}
            <div
              className="rounded-[12px] p-4"
              style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)' }}
            >
              <div className="mb-2.5 flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                  <ShieldAlert size={14} style={{ color: 'var(--danger)' }} />
                  当前追问锚定源码证据（{activeRound.stage}）
                </span>
                <span className="font-mono-code text-[11px]" style={{ color: 'var(--danger)' }}>
                  {activeRound.anchor_file.split('/').pop()}:L{activeRound.anchor_start}–L{activeRound.anchor_end}
                </span>
              </div>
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
                maxHeight="420px"
              />
            </div>
          </div>
        )}
      </main>

      {/* Right Examiner Panel: Question + User Answer + Live 3-Dimension Grading */}
      <aside
        className="flex w-[420px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderLeft: '1px solid var(--border)' }}
      >
        <div
          className="flex h-11 shrink-0 items-center justify-between px-3.5 text-[12.5px] font-semibold"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <span className="inline-flex items-center gap-1.5">
            <Sparkles size={13.5} style={{ color: 'var(--accent)' }} />
            考官深度追问与实时评分
          </span>
          {activeRound && (
            <span className="font-mono-code text-[11px]" style={{ color: 'var(--accent)' }}>
              {activeRound.stage}
            </span>
          )}
        </div>

        <div className="flex flex-1 flex-col gap-3.5 overflow-y-auto p-4">
          {activeRound && activeTopic && (
            <>
              {/* Examiner Question Bubble */}
              <div
                data-testid="drill-question-card"
                className="rounded-[10px] p-3.5"
                style={{ background: 'var(--accent-soft)', border: '1px solid var(--accent-border)' }}
              >
                <div className="mb-1.5 text-[11.5px] font-semibold" style={{ color: 'var(--accent)' }}>
                  {activeRound.stage} · {activeRound.title}
                </div>
                <p className="text-[12.5px] leading-[1.7]" style={{ color: 'var(--text-1)' }}>
                  {activeRound.question}
                </p>
              </div>

              {/* Answer Form */}
              <form onSubmit={handleSubmit} className="flex flex-col gap-2.5">
                <textarea
                  data-testid="drill-answer-input"
                  rows={5}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  placeholder="请结合左侧标红的源码行号、事务/锁边界与异常补偿逻辑组织你的回答..."
                  className="w-full resize-none rounded-[10px] p-3 text-[12.5px] leading-[1.6] outline-none"
                  style={{
                    background: 'var(--surface-subtle)',
                    border: '1px solid var(--border-strong)',
                    color: 'var(--text-1)',
                  }}
                />
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setShowRef((v) => !v)}
                    className="inline-flex items-center gap-1 text-[11.5px] font-medium cursor-pointer"
                    style={{ color: 'var(--text-2)' }}
                  >
                    {showRef ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                    {showRef ? '隐藏参考得分要点' : '查看参考得分要点'}
                  </button>
                  <button
                    type="submit"
                    data-testid="drill-submit-btn"
                    disabled={evaluating || draft.trim().length < 4}
                    className="inline-flex items-center gap-1.5 rounded-[8px] px-3.5 py-1.5 text-[12px] font-semibold cursor-pointer disabled:opacity-45"
                    style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
                  >
                    {evaluating ? <Loader2 size={13} className="animate-spin" /> : <Send size={12} />}
                    提交作答并评分
                  </button>
                </div>
              </form>

              {/* Collapsible Reference Points */}
              {(showRef || currentEval) && (
                <div
                  className="rounded-[10px] p-3 text-[12px]"
                  style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                >
                  <div className="mb-1 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
                    参考答辩得分要点
                  </div>
                  <p className="leading-[1.65]" style={{ color: 'var(--text-2)' }}>
                    {activeRound.reference_points}
                  </p>
                </div>
              )}

              {/* Live Grading Feedback */}
              {currentEval && (
                <div
                  data-testid="drill-evaluation-card"
                  className="rounded-[10px] p-3.5 space-y-2.5"
                  style={{
                    background: currentEval.passed ? 'var(--ok-soft)' : 'var(--warn-soft)',
                    border: `1px solid ${currentEval.passed ? 'var(--ok-border)' : 'var(--warn-border)'}`,
                  }}
                >
                  <div className="flex items-center justify-between">
                    <span
                      className="text-[12.5px] font-bold"
                      style={{ color: currentEval.passed ? 'var(--ok)' : 'var(--warn)' }}
                    >
                      {currentEval.passed ? '通过本层校验' : '建议补充细节'} · {currentEval.overall_score} / 100
                    </span>
                    <span className="font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                      {currentEval.source === 'llm' ? `LLM (${currentEval.model})` : '确定性要点评分'}
                    </span>
                  </div>

                  <p className="text-[12px] leading-[1.65]" style={{ color: 'var(--text-1)' }}>
                    {currentEval.feedback}
                  </p>

                  <div className="grid grid-cols-3 gap-1.5 font-mono-code text-[10.5px]">
                    <div className="rounded px-2 py-1" style={{ background: 'var(--surface)' }}>
                      架构 {currentEval.dimensions.architecture}
                    </div>
                    <div className="rounded px-2 py-1" style={{ background: 'var(--surface)' }}>
                      异常 {currentEval.dimensions.exception_handling}
                    </div>
                    <div className="rounded px-2 py-1" style={{ background: 'var(--surface)' }}>
                      源码 {currentEval.dimensions.code_grounding}
                    </div>
                  </div>

                  {currentEval.missing_points.length > 0 && (
                    <ul className="list-disc space-y-0.5 pl-4 text-[11.5px]" style={{ color: 'var(--text-2)' }}>
                      {currentEval.missing_points.map((pt, idx) => (
                        <li key={idx}>{pt}</li>
                      ))}
                    </ul>
                  )}

                  {activeRound.level < 4 && (
                    <button
                      type="button"
                      data-testid="drill-next-round-btn"
                      onClick={() => onSelectRound(activeTopic, activeRound.level + 1)}
                      className="inline-flex w-full items-center justify-center gap-1.5 rounded-[8px] py-1.5 text-[12px] font-semibold cursor-pointer"
                      style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
                    >
                      进入下一层追问 (L{activeRound.level + 1})
                      <ArrowRight size={13} />
                    </button>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </aside>
    </section>
  );
}
