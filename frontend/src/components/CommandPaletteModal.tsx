import { useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  Database,
  Download,
  GitCompareArrows,
  GraduationCap,
  Loader2,
  Moon,
  Network,
  Radar,
  RefreshCw,
  Search,
  ShieldAlert,
  X,
} from 'lucide-react';
import { atlasApi } from '../api/client';
import type { AtlasNode } from '../types/atlas';

export interface CommandAction {
  id: string;
  label: string;
  hint: string;
  icon: typeof Network;
  run: () => void;
}

interface CommandPaletteModalProps {
  open: boolean;
  repoId: string | null;
  repoName: string | null;
  onClose: () => void;
  onSelectNode: (node: AtlasNode) => void;
  onNavigate: (target: 'wiki' | 'graph' | 'lineage' | 'impact' | 'compare' | 'hotspots' | 'audit' | 'drill') => void;
  onIncrementalSync: () => void;
  onExportHtml: () => void;
  onToggleTheme: () => void;
}

export function CommandPaletteModal({
  open,
  repoId,
  repoName,
  onClose,
  onSelectNode,
  onNavigate,
  onIncrementalSync,
  onExportHtml,
  onToggleTheme,
}: CommandPaletteModalProps) {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<AtlasNode[]>([]);
  const [searching, setSearching] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setResults([]);
    const t = window.setTimeout(() => inputRef.current?.focus(), 40);
    return () => window.clearTimeout(t);
  }, [open]);

  useEffect(() => {
    if (!open || !repoId || query.trim().length < 2) {
      setResults([]);
      return;
    }
    let alive = true;
    setSearching(true);
    const timer = window.setTimeout(() => {
      void atlasApi
        .search(repoId, query.trim(), 12)
        .then((res) => {
          if (alive) setResults(res.items);
        })
        .catch(() => {
          if (alive) setResults([]);
        })
        .finally(() => {
          if (alive) setSearching(false);
        });
    }, 150);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [open, repoId, query]);

  if (!open) return null;

  const quickActions: CommandAction[] = [
    ...(repoId
      ? [
          { id: 'go-wiki', label: '打开 Living Architecture Wiki（活体架构百科）', hint: '百科', icon: BookOpen, run: () => onNavigate('wiki') },
          { id: 'go-graph', label: '打开三层交互式架构图谱与时序双轨', hint: '图谱', icon: Network, run: () => onNavigate('graph') },
          { id: 'go-lineage', label: '打开 SQL 数据表血缘与字段状态机', hint: '血缘', icon: Database, run: () => onNavigate('lineage') },
          { id: 'go-impact', label: '打开影响面沙盘（Blast Radius）', hint: '演化', icon: Radar, run: () => onNavigate('impact') },
          { id: 'go-compare', label: '打开 Git 提交版本对比与 PR 门禁', hint: '演化', icon: GitCompareArrows, run: () => onNavigate('compare') },
          { id: 'go-audit', label: '打开 Architecture X-Ray 架构体检', hint: '体检', icon: ShieldAlert, run: () => onNavigate('audit') },
          { id: 'go-drill', label: '打开源码级 4 层答辩教练与 STAR 讲稿', hint: '自测', icon: GraduationCap, run: () => onNavigate('drill') },
          { id: 'do-sync', label: '立即执行文件哈希增量热同步', hint: 'Watch', icon: RefreshCw, run: onIncrementalSync },
          { id: 'do-html', label: '导出单文件离线交互报告 (.html)', hint: '导出', icon: Download, run: onExportHtml },
        ]
      : []),
    { id: 'do-theme', label: '切换 Studio Light / Obsidian Carbon 主题', hint: '外观', icon: Moon, run: onToggleTheme },
  ];

  const qLow = query.trim().toLowerCase();
  const matchedActions = qLow
    ? quickActions.filter((a) => a.label.toLowerCase().includes(qLow) || a.hint.toLowerCase().includes(qLow))
    : quickActions;

  return (
    <div
      data-testid="command-palette-modal"
      className="fixed inset-0 z-50 flex items-start justify-center pt-20 px-4"
      style={{ background: 'rgba(12, 13, 16, 0.45)', backdropFilter: 'blur(3px)' }}
      onClick={onClose}
    >
      <div
        className="w-full max-w-[580px] overflow-hidden rounded-[14px]"
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border-strong)',
          boxShadow: 'var(--shadow-md)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-center gap-2.5 px-4 py-3"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <Search size={16} style={{ color: 'var(--accent)' }} />
          <input
            ref={inputRef}
            data-testid="command-palette-input"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') onClose();
            }}
            placeholder={repoName ? `在「${repoName}」中搜索符号、文件，或输入快捷命令...` : '输入快捷命令...'}
            className="flex-1 border-none bg-transparent text-[13.5px] outline-none"
            style={{ color: 'var(--text-1)' }}
          />
          {searching && <Loader2 size={14} className="animate-spin" style={{ color: 'var(--text-3)' }} />}
          <button
            type="button"
            onClick={onClose}
            className="grid h-6 w-6 place-items-center rounded cursor-pointer"
            style={{ color: 'var(--text-3)' }}
          >
            <X size={14} />
          </button>
        </div>

        <div className="max-h-[420px] overflow-y-auto p-2 space-y-2">
          {results.length > 0 && (
            <div>
              <div className="px-2.5 py-1 text-[10.5px] font-semibold" style={{ color: 'var(--text-3)' }}>
                代码节点直达 ({results.length})
              </div>
              {results.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => {
                    onSelectNode(n);
                    onClose();
                  }}
                  className="flex w-full items-center justify-between gap-2 rounded-[8px] px-2.5 py-2 text-left cursor-pointer hover:bg-[var(--surface-hover)]"
                >
                  <div className="min-w-0">
                    <div className="truncate font-mono-code text-[12px] font-semibold" style={{ color: 'var(--text-1)' }}>
                      {n.name}
                    </div>
                    <div className="truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                      {n.file_path || n.qualified_name}
                    </div>
                  </div>
                  <span
                    className="shrink-0 rounded px-1.5 py-px font-mono-code text-[10px]"
                    style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                  >
                    {n.level.split('_')[0]} · {n.kind}
                  </span>
                </button>
              ))}
            </div>
          )}

          {matchedActions.length > 0 && (
            <div>
              <div className="px-2.5 py-1 text-[10.5px] font-semibold" style={{ color: 'var(--text-3)' }}>
                快捷工作台指令
              </div>
              {matchedActions.map((act) => {
                const Icon = act.icon;
                return (
                  <button
                    key={act.id}
                    type="button"
                    data-testid={`cmd-${act.id}`}
                    onClick={() => {
                      act.run();
                      onClose();
                    }}
                    className="flex w-full items-center justify-between gap-2 rounded-[8px] px-2.5 py-2 text-left cursor-pointer hover:bg-[var(--surface-hover)]"
                  >
                    <span className="inline-flex items-center gap-2 text-[12.5px]" style={{ color: 'var(--text-1)' }}>
                      <Icon size={14} style={{ color: 'var(--accent)' }} />
                      {act.label}
                    </span>
                    <span
                      className="rounded px-1.5 py-px text-[10.5px]"
                      style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-3)' }}
                    >
                      {act.hint}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
