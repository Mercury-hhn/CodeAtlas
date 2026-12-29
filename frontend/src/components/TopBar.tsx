import {
  BookOpen,
  Command,
  Download,
  FolderOpen,
  GitBranch,
  GitCompareArrows,
  Loader2,
  Moon,
  Network,
  Radio,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  Terminal,
} from 'lucide-react';
import { isTauriDesktop } from '../desktop/bridge';
import type { ThemeMode, ViewMode, WatchStatusResponse } from '../types/atlas';

interface TopBarProps {
  activeView: ViewMode;
  onChangeView: (view: ViewMode) => void;
  theme: ThemeMode;
  onToggleTheme: () => void;
  onOpenSettings: () => void;
  onOpenMcpConfig?: () => void;
  onOpenCommandPalette: () => void;
  onExportHtmlReport: () => void;
  exportingHtml: boolean;
  watchStatus: WatchStatusResponse | null;
  syncing: boolean;
  onToggleWatch: () => void;
  hasActiveRepo: boolean;
  hasImpactTarget: boolean;
  engineOnline: boolean;
  llmConfigured: boolean;
  llmModel: string | null;
}

export function TopBar({
  activeView,
  onChangeView,
  theme,
  onToggleTheme,
  onOpenSettings,
  onOpenMcpConfig,
  onOpenCommandPalette,
  onExportHtmlReport,
  exportingHtml,
  watchStatus,
  syncing,
  onToggleWatch,
  hasActiveRepo,
  hasImpactTarget,
  engineOnline,
  llmConfigured,
  llmModel,
}: TopBarProps) {
  const isWatching = Boolean(watchStatus?.active);

  return (
    <header
      className="flex h-12 shrink-0 items-center justify-between gap-2 px-4 select-none z-20"
      style={{
        background: 'var(--surface)',
        borderBottom: '1px solid var(--border)',
      }}
    >
      {/* Brand */}
      <div className="flex shrink-0 items-center gap-2">
        <div
          className="grid h-6 w-6 place-items-center rounded-[6px]"
          style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
        >
          <GitBranch size={13} strokeWidth={2} />
        </div>
        <span className="text-[14px] font-semibold tracking-[-0.02em]" style={{ color: 'var(--text-1)' }}>
          CodeAtlas
        </span>
        <span
          className="rounded-full px-1.5 py-px text-[10.5px] font-semibold"
          style={{
            color: 'var(--accent)',
            background: 'var(--accent-soft)',
            border: '1px solid var(--accent-border)',
          }}
        >
          v1.0
        </span>
      </div>

      {/* 5 Consolidated Studio Workspaces */}
      <nav
        aria-label="主工作区切换"
        className="inline-flex items-center gap-0.5 rounded-[9px] p-[3px]"
        style={{
          background: 'var(--surface-subtle)',
          border: '1px solid var(--border)',
        }}
      >
        {(
          [
            { key: 'import', label: '工作区', icon: FolderOpen, requiresRepo: false },
            { key: 'wiki', label: '架构百科', icon: BookOpen, requiresRepo: true },
            { key: 'graph', label: '架构图谱', icon: Network, requiresRepo: true },
            { key: 'evolution', label: '变更与演化', icon: GitCompareArrows, requiresRepo: true },
            { key: 'quality', label: '体检与自测', icon: ShieldCheck, requiresRepo: true },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          const disabled = tab.requiresRepo && !hasActiveRepo;
          const active = activeView === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              data-testid={`nav-${tab.key}`}
              disabled={disabled}
              onClick={() => onChangeView(tab.key)}
              className="inline-flex items-center gap-1.5 rounded-[6px] px-3 py-1 text-[12.5px] transition-all whitespace-nowrap"
              style={{
                background: active ? 'var(--surface)' : 'transparent',
                color: active ? 'var(--text-1)' : 'var(--text-2)',
                fontWeight: active ? 600 : 500,
                boxShadow: active ? 'var(--shadow-xs)' : 'none',
                opacity: disabled ? 0.45 : 1,
                cursor: disabled ? 'not-allowed' : 'pointer',
              }}
            >
              <Icon size={13.5} strokeWidth={1.7} />
              {tab.label}
              {tab.key === 'evolution' && hasImpactTarget && (
                <span
                  className="rounded px-1 text-[9.5px] font-medium"
                  style={{ background: 'var(--danger-soft)', color: 'var(--danger)' }}
                >
                  推演中
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Right Studio Actions: ⌘K Palette + Watch Live Sync + Offline HTML + LLM + Theme */}
      <div className="flex shrink-0 items-center gap-1.5">
        <button
          type="button"
          data-testid="open-command-palette-btn"
          onClick={onOpenCommandPalette}
          title="打开全局命令面板 (Ctrl+K / ⌘K)"
          className="inline-flex h-[30px] items-center gap-1.5 rounded-[8px] px-2.5 text-[11.5px] cursor-pointer whitespace-nowrap"
          style={{
            background: 'var(--surface-subtle)',
            border: '1px solid var(--border)',
            color: 'var(--text-2)',
          }}
        >
          <Command size={12.5} />
          <span className="hidden xl:inline">快捷指令</span>
          <kbd
            className="rounded px-1 font-mono-code text-[10px]"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-3)' }}
          >
            ⌘K
          </kbd>
        </button>

        {hasActiveRepo && (
          <>
            <button
              type="button"
              data-testid="toggle-watch-btn"
              onClick={onToggleWatch}
              title={
                isWatching
                  ? `已开启增量热监听（版本 r${watchStatus?.revision || 0}），点击关闭`
                  : '开启文件哈希监听，保存代码自动增量刷新图谱'
              }
              className="inline-flex h-[30px] items-center gap-1.5 rounded-[8px] px-2 text-[11.5px] font-medium cursor-pointer whitespace-nowrap"
              style={{
                background: isWatching ? 'var(--ok-soft)' : 'var(--surface-subtle)',
                color: isWatching ? 'var(--ok)' : 'var(--text-2)',
                border: `1px solid ${isWatching ? 'var(--ok-border)' : 'var(--border)'}`,
              }}
            >
              {syncing ? (
                <Loader2 size={12} className="animate-spin" />
              ) : (
                <Radio size={12.5} className={isWatching ? 'animate-pulse' : ''} />
              )}
              <span className="hidden lg:inline">{isWatching ? `监听中 r${watchStatus?.revision || 0}` : '热监听'}</span>
            </button>

            <button
              type="button"
              data-testid="export-html-report-btn"
              disabled={exportingHtml}
              onClick={onExportHtmlReport}
              title="一键导出单文件离线交互报告 (.html)，无需后端双击即看"
              className="inline-flex h-[30px] items-center gap-1 rounded-[8px] px-2 text-[11.5px] font-medium cursor-pointer whitespace-nowrap disabled:opacity-50"
              style={{
                background: 'var(--surface-subtle)',
                color: 'var(--text-2)',
                border: '1px solid var(--border)',
              }}
            >
              {exportingHtml ? <Loader2 size={12} className="animate-spin" /> : <Download size={12.5} />}
              <span className="hidden xl:inline">离线报告</span>
            </button>
          </>
        )}

        {isTauriDesktop() && onOpenMcpConfig && (
          <button
            type="button"
            data-testid="open-mcp-config-btn"
            onClick={onOpenMcpConfig}
            title="复制本地 MCP 客户端配置（Cursor / Claude Code / Codex）"
            className="inline-flex h-[30px] items-center gap-1 rounded-[8px] px-2 text-[11.5px] font-medium cursor-pointer whitespace-nowrap"
            style={{
              background: 'var(--surface-subtle)',
              color: 'var(--text-2)',
              border: '1px solid var(--border)',
            }}
          >
            <Terminal size={12} />
            <span>MCP</span>
          </button>
        )}

        <button
          type="button"
          data-testid="open-llm-settings-btn"
          onClick={onOpenSettings}
          className="inline-flex h-[30px] items-center gap-1.5 rounded-[8px] px-2.5 text-[11.5px] font-medium transition-colors cursor-pointer whitespace-nowrap"
          style={{
            background: llmConfigured ? 'var(--ok-soft)' : 'var(--accent-soft)',
            color: llmConfigured ? 'var(--ok)' : 'var(--accent)',
            border: `1px solid ${llmConfigured ? 'var(--ok-border)' : 'var(--accent-border)'}`,
          }}
        >
          <SlidersHorizontal size={12.5} strokeWidth={1.8} />
          <span className="max-w-[130px] truncate">{llmConfigured ? `LLM · ${llmModel || '已配置'}` : '配置 AI'}</span>
        </button>

        {!engineOnline && (
          <span
            className="rounded-full px-2 py-0.5 text-[10.5px] font-medium"
            style={{ background: 'var(--danger-soft)', color: 'var(--danger)' }}
          >
            离线
          </span>
        )}

        <button
          type="button"
          data-testid="theme-toggle"
          onClick={onToggleTheme}
          title={theme === 'light' ? '切换 Obsidian Carbon 暗色主题' : '切换 Studio Light 浅色主题'}
          aria-label="切换浅色或暗色主题"
          className="grid h-[30px] w-[30px] place-items-center rounded-[7px] transition-colors cursor-pointer"
          style={{
            border: '1px solid var(--border)',
            background: 'var(--surface)',
            color: 'var(--text-2)',
          }}
        >
          {theme === 'light' ? <Moon size={14.5} strokeWidth={1.7} /> : <Sun size={14.5} strokeWidth={1.7} />}
        </button>
      </div>
    </header>
  );
}
