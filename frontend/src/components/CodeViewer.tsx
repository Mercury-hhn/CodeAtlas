import { Fragment, useEffect, useMemo, useRef } from 'react';
import { ArrowUpRight, ExternalLink, Eye, EyeOff, Loader2, Sparkles } from 'lucide-react';
import { emitDesktopToast, isTauriDesktop, openExternalUri } from '../desktop/bridge';
import type { AnnotateResponse, CodeCallLink, SourceFileResponse } from '../types/atlas';
import { tokenizeLine } from '../utils/syntax';

interface CodeViewerProps {
  source: SourceFileResponse | null;
  loading: boolean;
  error: string | null;
  repoRootPath?: string | null;
  highlightMode?: 'accent' | 'danger';
  annotationsEnabled: boolean;
  annotationsLoading: boolean;
  annotationData: AnnotateResponse | null;
  onToggleAnnotations: () => void;
  onTraceCallLink?: (link: CodeCallLink) => void;
  maxHeight?: string;
}

function buildIdeUri(scheme: 'vscode' | 'cursor', repoRoot: string, relPath: string, line: number): string {
  const cleanRoot = repoRoot.replace(/\\/g, '/').replace(/\/+$/, '');
  const cleanRel = relPath.replace(/\\/g, '/').replace(/^\/+/, '');
  const full = cleanRoot.startsWith('/') ? `${cleanRoot}/${cleanRel}` : `/${cleanRoot}/${cleanRel}`;
  return `${scheme}://file${full}:${Math.max(1, line)}`;
}

export function CodeViewer({
  source,
  loading,
  error,
  repoRootPath,
  highlightMode = 'accent',
  annotationsEnabled,
  annotationsLoading,
  annotationData,
  onToggleAnnotations,
  onTraceCallLink,
  maxHeight = '340px',
}: CodeViewerProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const annotationsByLine = useMemo(() => {
    const map = new Map<number, { text: string; kind: string }>();
    if (!annotationsEnabled || !annotationData) return map;
    for (const item of annotationData.annotations) {
      map.set(item.line, { text: item.text, kind: item.kind });
    }
    return map;
  }, [annotationsEnabled, annotationData]);

  const callLinksByLine = useMemo(() => {
    const map = new Map<number, CodeCallLink[]>();
    if (!source?.call_links?.length) return map;
    for (const link of source.call_links) {
      const list = map.get(link.line) || [];
      list.push(link);
      map.set(link.line, list);
    }
    return map;
  }, [source?.call_links]);

  useEffect(() => {
    if (!source || !scrollRef.current) return;
    const targetLine = source.highlight[0];
    const el = scrollRef.current.querySelector(`[data-line="${targetLine}"]`);
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ block: 'center', behavior: 'instant' as ScrollBehavior });
    }
  }, [source?.path, source?.highlight[0], source?.highlight[1], annotationsEnabled, annotationData]);

  if (loading) {
    return (
      <div
        className="flex items-center justify-center gap-2 rounded-[10px] py-10 text-[12px]"
        style={{
          border: '1px solid var(--border)',
          background: 'var(--code-bg)',
          color: 'var(--text-3)',
        }}
      >
        <Loader2 size={14} className="animate-spin" />
        正在加载源码片段...
      </div>
    );
  }

  if (error) {
    return (
      <div
        className="rounded-[10px] p-3 text-[12px]"
        style={{
          border: '1px solid var(--danger-border)',
          background: 'var(--danger-soft)',
          color: 'var(--danger)',
        }}
      >
        读取源码失败：{error}
      </div>
    );
  }

  if (!source) {
    return (
      <div
        className="rounded-[10px] px-4 py-8 text-center text-[12px]"
        style={{
          border: '1px solid var(--border)',
          background: 'var(--code-bg)',
          color: 'var(--text-3)',
        }}
      >
        点击画布中的文件、符号或调用边，此处将高亮定位到精确源码行号
      </div>
    );
  }

  const [hlStart, hlEnd] = source.highlight;
  const hlClass = highlightMode === 'danger' ? 'hl-danger' : 'hl';
  const shortPath = source.path.length > 48 ? `.../${source.path.slice(-45)}` : source.path;
  const totalCallLinks = source.call_links?.length || 0;

  return (
    <div
      data-testid="code-viewer"
      className="overflow-hidden rounded-[10px]"
      style={{
        border: '1px solid var(--border)',
        background: 'var(--code-bg)',
      }}
    >
      {/* Code Header Bar */}
      <div
        className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
        style={{
          background: 'var(--surface-subtle)',
          borderBottom: '1px solid var(--border)',
        }}
      >
        <div className="min-w-0 flex-1">
          <div
            title={source.path}
            className="truncate font-mono-code text-[11px]"
            style={{ color: 'var(--text-2)' }}
          >
            {shortPath}
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <span
            className="font-mono-code text-[11px] font-semibold"
            style={{ color: highlightMode === 'danger' ? 'var(--danger)' : 'var(--accent)' }}
          >
            L{hlStart}–L{hlEnd}
          </span>

          {repoRootPath && (
            <>
              <a
                href={buildIdeUri('cursor', repoRootPath, source.path, hlStart)}
                data-testid="open-in-cursor-link"
                title="在 Cursor 中直接打开当前精确行号"
                onClick={(e) => {
                  if (!isTauriDesktop()) return;
                  e.preventDefault();
                  const uri = buildIdeUri('cursor', repoRootPath, source.path, hlStart);
                  void openExternalUri(uri).catch((err) => {
                    emitDesktopToast(`打开 Cursor 失败：${err instanceof Error ? err.message : String(err)}`, 'error');
                  });
                }}
                className="inline-flex items-center gap-0.5 rounded-[5px] px-1.5 py-0.5 text-[10.5px] font-medium no-underline"
                style={{
                  background: 'var(--surface)',
                  color: 'var(--text-2)',
                  border: '1px solid var(--border)',
                }}
              >
                <ExternalLink size={10} />
                Cursor
              </a>
              <a
                href={buildIdeUri('vscode', repoRootPath, source.path, hlStart)}
                data-testid="open-in-vscode-link"
                title="在 VS Code 中直接打开当前精确行号"
                onClick={(e) => {
                  if (!isTauriDesktop()) return;
                  e.preventDefault();
                  const uri = buildIdeUri('vscode', repoRootPath, source.path, hlStart);
                  void openExternalUri(uri).catch((err) => {
                    emitDesktopToast(`打开 VS Code 失败：${err instanceof Error ? err.message : String(err)}`, 'error');
                  });
                }}
                className="inline-flex items-center gap-0.5 rounded-[5px] px-1.5 py-0.5 text-[10.5px] font-medium no-underline"
                style={{
                  background: 'var(--surface)',
                  color: 'var(--text-2)',
                  border: '1px solid var(--border)',
                }}
              >
                <ExternalLink size={10} />
                VS Code
              </a>
            </>
          )}

          <button
            type="button"
            data-testid="ai-annotate-toggle"
            onClick={onToggleAnnotations}
            disabled={annotationsLoading}
            title="只读虚拟行内注释层，绝不修改磁盘原始源码文件"
            className="inline-flex items-center gap-1 rounded-[6px] px-2 py-0.5 text-[11px] font-medium transition-colors cursor-pointer"
            style={{
              background: annotationsEnabled ? 'var(--accent-soft)' : 'var(--surface)',
              color: annotationsEnabled ? 'var(--accent)' : 'var(--text-2)',
              border: `1px solid ${annotationsEnabled ? 'var(--accent-border)' : 'var(--border)'}`,
            }}
          >
            {annotationsLoading ? (
              <Loader2 size={11.5} className="animate-spin" />
            ) : annotationsEnabled ? (
              <Eye size={11.5} />
            ) : (
              <Sparkles size={11.5} />
            )}
            <span>{annotationsEnabled ? 'AI 注释已开启' : 'AI 补全注释'}</span>
          </button>
        </div>
      </div>

      {/* Click-to-Trace interactive hint strip */}
      {onTraceCallLink && totalCallLinks > 0 && (
        <div
          className="flex items-center justify-between px-3 py-1 text-[10.5px]"
          style={{
            background: 'var(--surface)',
            borderBottom: '1px solid var(--border)',
            color: 'var(--text-3)',
          }}
        >
          <span className="inline-flex items-center gap-1">
            <ArrowUpRight size={11} style={{ color: 'var(--accent)' }} />
            双向代码穿梭：已解析 {totalCallLinks} 处内部调用，点击蓝色下划线调用可展开图谱下钻
          </span>
        </div>
      )}

      {/* Subtle Readonly Hint Strip when comments are sparse OR AI overlay active */}
      {annotationsEnabled && annotationData ? (
        <div
          className="flex items-center justify-between px-3 py-1.5 text-[11px]"
          style={{
            background: 'var(--ai-bg)',
            borderBottom: '1px solid var(--border)',
            color: 'var(--text-2)',
          }}
        >
          <span className="inline-flex items-center gap-1.5">
            <span className="ai-badge">AI</span>
            <span>
              已叠加 {annotationData.annotations.length} 条只读虚拟注释（不改写原文件）
            </span>
          </span>
          <span className="font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
            {annotationData.source === 'llm' ? 'LLM' : 'AST 离线'}
            {annotationData.cached ? ' · 缓存命中' : ''}
          </span>
        </div>
      ) : !source.has_comments ? (
        <div
          className="flex items-center justify-between px-3 py-1 text-[11px]"
          style={{
            background: 'var(--surface-subtle)',
            borderBottom: '1px solid var(--border)',
            color: 'var(--text-3)',
          }}
        >
          <span>当前片段原生注释较少，可一键开启只读虚拟注释辅助阅读</span>
          <button
            type="button"
            onClick={onToggleAnnotations}
            className="inline-flex items-center gap-1 font-medium cursor-pointer"
            style={{ color: 'var(--accent)' }}
          >
            <EyeOff size={11} className="hidden" />
            立即补全
          </button>
        </div>
      ) : null}

      {/* Code Lines */}
      <div ref={scrollRef} className="overflow-auto py-2" style={{ maxHeight }}>
        {source.lines.map((ln) => {
          const isHighlighted = ln.line >= hlStart && ln.line <= hlEnd;
          const virtualNote = annotationsByLine.get(ln.line);
          const lineLinks = callLinksByLine.get(ln.line) || [];
          const tokens = tokenizeLine(ln.text, source.language);

          // Track which call_links were rendered inline on tokens
          const matchedInlineIds = new Set<string>();

          const renderedTokens = tokens.map((tok, i) => {
            if (onTraceCallLink && lineLinks.length > 0 && tok.type !== 'cm' && tok.type !== 'str') {
              const hit = lineLinks.find(
                (cl) =>
                  cl.token &&
                  (tok.text === cl.token ||
                    (tok.type === 'plain' && tok.text.trim() === cl.token)),
              );
              if (hit) {
                matchedInlineIds.add(hit.target_id);
                return (
                  <span
                    key={i}
                    role="button"
                    tabIndex={0}
                    data-testid="code-call-link"
                    data-target-name={hit.target_name}
                    title={`点击穿梭至 ${hit.target_name} (${hit.edge_kind})`}
                    onClick={() => onTraceCallLink(hit)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        onTraceCallLink(hit);
                      }
                    }}
                    className="code-call-link"
                  >
                    {tok.text}
                  </span>
                );
              }
            }
            return tok.type === 'plain' ? (
              <Fragment key={i}>{tok.text}</Fragment>
            ) : (
              <span key={i} className={`tok-${tok.type}`}>
                {tok.text}
              </span>
            );
          });

          // Any call links on this line not literally matched as an identifier token (e.g. SQL table or HTTP route)
          const extraLinks = onTraceCallLink
            ? lineLinks.filter((cl) => !matchedInlineIds.has(cl.target_id))
            : [];

          return (
            <Fragment key={ln.line}>
              {virtualNote && (
                <div className="ai-comment-row" data-testid="ai-virtual-comment">
                  <span className="ai-badge">AI</span>
                  <span>{virtualNote.text}</span>
                </div>
              )}
              <div
                data-line={ln.line}
                className={`code-line ${isHighlighted ? hlClass : ''}`}
              >
                <span className="code-ln">{ln.line}</span>
                <span className="flex-1">
                  {renderedTokens}
                  {extraLinks.length > 0 && (
                    <span className="ml-2 inline-flex flex-wrap gap-1 align-middle">
                      {extraLinks.map((cl) => (
                        <button
                          key={`${ln.line}-${cl.target_id}`}
                          type="button"
                          data-testid="code-call-link"
                          data-target-name={cl.target_name}
                          onClick={() => onTraceCallLink?.(cl)}
                          title={`点击穿梭至 ${cl.target_name} (${cl.edge_kind})`}
                          className="inline-flex items-center gap-0.5 rounded px-1.5 py-0 font-mono-code text-[10px] leading-[1.45] cursor-pointer"
                          style={{
                            background: 'var(--accent-soft)',
                            color: 'var(--accent)',
                            border: '1px solid var(--accent-border)',
                          }}
                        >
                          <ArrowUpRight size={9.5} />
                          {cl.edge_kind === 'WRITES' || cl.edge_kind === 'READS'
                            ? `${cl.edge_kind} ${cl.target_name}`
                            : cl.target_name}
                        </button>
                      ))}
                    </span>
                  )}
                </span>
              </div>
            </Fragment>
          );
        })}
      </div>
    </div>
  );
}
