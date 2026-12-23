import { useEffect, useState } from 'react';
import { Check, Copy, Download, FileCode2, Loader2, X } from 'lucide-react';
import { atlasApi } from '../api/client';
import type { ExportContextResponse } from '../types/atlas';

interface ExportContextModalProps {
  open: boolean;
  repoId: string | null;
  mode: 'subgraph' | 'impact' | 'git_diff' | 'tour' | 'audit';
  nodeIds: string[];
  title?: string;
  initialFormat?: 'agent_md' | 'architecture_md' | 'mermaid';
  onClose: () => void;
}

export function ExportContextModal({
  open,
  repoId,
  mode,
  nodeIds,
  title,
  initialFormat = 'agent_md',
  onClose,
}: ExportContextModalProps) {
  const [format, setFormat] = useState<'agent_md' | 'architecture_md' | 'mermaid'>(initialFormat);
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<ExportContextResponse | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setFormat(initialFormat);
  }, [initialFormat, open]);

  useEffect(() => {
    if (!open || !repoId) return;
    setLoading(true);
    setCopied(false);
    void atlasApi
      .exportContext(repoId, {
        mode,
        node_ids: nodeIds,
        format,
        title,
      })
      .then(setData)
      .finally(() => setLoading(false));
  }, [open, repoId, mode, nodeIds.join(','), format, title]);

  if (!open) return null;

  const handleCopy = async () => {
    if (!data?.content) return;
    try {
      await navigator.clipboard.writeText(data.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Fallback
    }
  };

  const handleDownload = () => {
    if (!data?.content) return;
    const blob = new Blob([data.content], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = data.filename || 'codeatlas_export.md';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div
      data-testid="export-context-modal"
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: 'rgba(12, 13, 16, 0.48)', backdropFilter: 'blur(3px)' }}
      onClick={onClose}
    >
      <div
        className="flex max-h-[82vh] w-full max-w-[720px] flex-col overflow-hidden rounded-[14px]"
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          boxShadow: 'var(--shadow-md)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-center justify-between px-5 py-3.5"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <div className="flex items-center gap-2">
            <FileCode2 size={15} style={{ color: 'var(--accent)' }} />
            <span className="text-[14px] font-semibold">导出工程上下文与架构文档</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="grid h-7 w-7 place-items-center rounded-[7px] cursor-pointer"
            style={{ color: 'var(--text-3)' }}
          >
            <X size={15} />
          </button>
        </div>

        <div className="flex items-center justify-between gap-2 px-5 py-2.5" style={{ borderBottom: '1px solid var(--border)', background: 'var(--surface-subtle)' }}>
          <div className="inline-flex gap-1 rounded-[8px] p-0.5" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
            {(
              [
                { id: 'agent_md', label: 'Copy for Codex / Cursor' },
                { id: 'architecture_md', label: 'ARCHITECTURE.md' },
                { id: 'mermaid', label: 'Mermaid 拓扑图' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setFormat(opt.id)}
                className="rounded-[6px] px-2.5 py-1 text-[11.5px] font-medium cursor-pointer"
                style={{
                  background: format === opt.id ? 'var(--accent-soft)' : 'transparent',
                  color: format === opt.id ? 'var(--accent)' : 'var(--text-2)',
                }}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {data && (
            <span className="font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
              {data.char_count.toLocaleString()} 字符 · 约 {data.estimated_tokens.toLocaleString()} tokens
            </span>
          )}
        </div>

        <div className="flex-1 overflow-auto p-4" style={{ background: 'var(--code-bg)' }}>
          {loading ? (
            <div className="flex items-center justify-center py-12 text-[12px]" style={{ color: 'var(--text-3)' }}>
              <Loader2 size={14} className="mr-2 animate-spin" />
              正在打包图谱拓扑与校验源码切片...
            </div>
          ) : (
            <pre
              data-testid="export-preview-text"
              className="whitespace-pre-wrap break-words font-mono-code text-[11.5px] leading-[1.65]"
              style={{ color: 'var(--text-1)' }}
            >
              {data?.content || ''}
            </pre>
          )}
        </div>

        <div
          className="flex items-center justify-end gap-2 px-5 py-3"
          style={{ borderTop: '1px solid var(--border)', background: 'var(--surface-subtle)' }}
        >
          <button
            type="button"
            onClick={handleDownload}
            disabled={!data}
            className="inline-flex h-8 items-center gap-1.5 rounded-[8px] px-3 text-[12px] font-medium cursor-pointer"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border-strong)',
              color: 'var(--text-1)',
            }}
          >
            <Download size={13} />
            下载文件
          </button>
          <button
            type="button"
            data-testid="copy-export-btn"
            onClick={() => void handleCopy()}
            disabled={!data}
            className="inline-flex h-8 items-center gap-1.5 rounded-[8px] px-4 text-[12px] font-semibold cursor-pointer"
            style={{
              background: 'var(--text-1)',
              color: 'var(--surface)',
            }}
          >
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? '已复制到剪贴板' : '一键复制'}
          </button>
        </div>
      </div>
    </div>
  );
}
