import { useEffect, useRef, useState } from 'react';
import {
  Activity,
  Database,
  Download,
  Folder,
  FolderOpen,
  Layers,
  Loader2,
  Lock,
  Network,
  Play,
  Radar,
  Trash2,
  Zap,
} from 'lucide-react';
import {
  emitDesktopToast,
  inspectDroppedPaths,
  isTauriDesktop,
  pickRepositoryFolder,
  subscribeFileDrop,
} from '../desktop/bridge';
import type {
  FederatedGraphResponse,
  FederatedWorkspace,
  RepoStatus,
  RepoSummary,
} from '../types/atlas';

interface RepoImportViewProps {
  repos: RepoSummary[];
  indexingStatus: RepoStatus | null;
  indexingError: string | null;
  onStartIndex: (rootPath: string, alias?: string) => Promise<void>;
  onOpenRepo: (repo: RepoSummary, targetView?: 'graph' | 'impact') => void;
  onDeleteRepo: (repoId: string) => Promise<void>;
  onDownloadHtmlReport?: (repoId: string) => void;
  // V1.0 Multi-Repo Federation
  workspaces?: FederatedWorkspace[];
  activeFederation?: FederatedGraphResponse | null;
  federationLoading?: boolean;
  onCreateFederation?: (name: string, repoIds: string[]) => Promise<void>;
  onOpenFederation?: (workspaceId: string) => Promise<void>;
  onDeleteFederation?: (workspaceId: string) => Promise<void>;
}

const LANGUAGE_CHIPS = [
  { label: 'Java (Spring / Dubbo)', color: '#1d4ed8' },
  { label: 'Python (FastAPI / Pytest)', color: '#059669' },
  { label: 'TypeScript / JavaScript', color: '#d97706' },
  { label: 'Vue 3 SFC（行号偏移校准）', color: '#0ea5e9' },
];

function formatDuration(ms: number): string {
  if (!ms || ms < 100) return '<0.1s';
  return `${(ms / 1000).toFixed(1)}s`;
}

function summarizeLanguages(langs: Record<string, number>): string {
  const entries = Object.entries(langs).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return '等待索引源码语言统计';
  return entries.map(([k, v]) => `${k.toUpperCase()} ${v}`).join(' · ');
}

export function RepoImportView({
  repos,
  indexingStatus,
  indexingError,
  onStartIndex,
  onOpenRepo,
  onDeleteRepo,
  onDownloadHtmlReport,
  workspaces = [],
  activeFederation = null,
  federationLoading = false,
  onCreateFederation,
  onOpenFederation,
  onDeleteFederation,
}: RepoImportViewProps) {
  const [rootPath, setRootPath] = useState('');
  const [alias, setAlias] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [fedName, setFedName] = useState('');
  const [fedSelectedIds, setFedSelectedIds] = useState<string[]>([]);
  const [isDragOver, setIsDragOver] = useState(false);
  const [dropError, setDropError] = useState<string | null>(null);
  const submitBtnRef = useRef<HTMLButtonElement | null>(null);
  const isDesktop = isTauriDesktop();

  useEffect(() => {
    if (!isDesktop) return;
    return subscribeFileDrop((ev) => {
      if (ev.type === 'enter' || ev.type === 'over') {
        setIsDragOver(true);
        return;
      }
      if (ev.type === 'leave') {
        setIsDragOver(false);
        return;
      }
      setIsDragOver(false);
      if (!ev.paths.length) return;

      void inspectDroppedPaths(ev.paths)
        .then((items) => {
          if (!items.length) return;
          const validDirs = items.filter((item) => item.exists && item.is_dir);
          if (items.length === 1) {
            const single = items[0];
            if (single.exists && single.is_dir) {
              setDropError(null);
              setRootPath(single.path);
              emitDesktopToast(`已填入目录：${single.name}`, 'success');
              submitBtnRef.current?.focus();
            } else if (single.exists && !single.is_dir) {
              setDropError(`不支持直接导入单个文件（${single.name}），请拖入代码仓库根目录文件夹`);
            } else {
              setDropError(`拖入路径不存在或不可访问：${single.name || single.path}`);
            }
            return;
          }
          if (validDirs.length >= 1) {
            const firstDir = validDirs[0];
            const ignored = items.length - 1;
            setDropError(null);
            setRootPath(firstDir.path);
            emitDesktopToast(
              `一次仅支持导入 1 个仓库，已自动选取首个目录：${firstDir.name}（其余 ${ignored} 项已忽略）`,
              'info',
            );
            submitBtnRef.current?.focus();
          } else {
            setDropError('拖入内容不包含有效文件夹，请拖入代码仓库根目录文件夹');
          }
        })
        .catch((err) => {
          setDropError(`无法读取拖入路径：${err instanceof Error ? err.message : String(err)}`);
        });
    });
  }, [isDesktop]);

  const handleBrowseFolder = async () => {
    try {
      const picked = await pickRepositoryFolder('选择本地代码仓库目录');
      if (picked) {
        setDropError(null);
        setRootPath(picked);
        submitBtnRef.current?.focus();
      }
    } catch (err) {
      setDropError(`打开目录选择框失败：${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rootPath.trim() || submitting) return;
    setDropError(null);
    setSubmitting(true);
    try {
      await onStartIndex(rootPath.trim(), alias.trim() || undefined);
    } finally {
      setSubmitting(false);
    }
  };

  const activeStage = indexingStatus?.stage || '';
  const stepOrder = ['scanning', 'parsing', 'building_graph', 'persisting', 'done'];
  const currentStepIdx = stepOrder.indexOf(activeStage);
  const conf = indexingStatus?.confidence_counts;
  const confTotal = conf ? Math.max(1, conf.exact + conf.inferred + conf.heuristic) : 1;

  return (
    <section className="studio-dot-grid flex-1 overflow-y-auto px-10 py-10">
      <div className="mx-auto max-w-[1040px]">
        {/* Header */}
        <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1
              className="text-[28px] font-bold leading-[1.2] tracking-[-0.03em]"
              style={{ color: 'var(--text-1)' }}
            >
              把真实代码库展开为可交互的架构图纸
            </h1>
            <p className="mt-2 max-w-[620px] text-[14px]" style={{ color: 'var(--text-2)' }}>
              基于 Tree-sitter AST 静态解析与 NetworkX 依赖建图，按模块、文件、符号三层渐进下钻；纯本地运行，无需外部图数据库或云端上传。
            </p>
          </div>
          <div className="flex items-center gap-4 text-[12px]" style={{ color: 'var(--text-2)' }}>
            <span className="inline-flex items-center gap-1.5">
              <Lock size={13} strokeWidth={1.8} />
              代码不出本机
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Zap size={13} strokeWidth={1.8} />
              无 LLM Key 可离线使用
            </span>
          </div>
        </div>

        {/* Command Input Card */}
        <form
          onSubmit={handleSubmit}
          data-testid="repo-import-form"
          className="relative mb-6 rounded-[14px] px-[22px] py-5 transition-colors"
          style={{
            background: 'var(--surface)',
            border: isDragOver ? '2px dashed var(--accent)' : '1px solid var(--border)',
            boxShadow: 'var(--shadow-sm)',
          }}
        >
          {isDragOver && (
            <div
              data-testid="repo-drop-overlay"
              className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center rounded-[13px] text-[13.5px] font-semibold"
              style={{
                background: 'rgba(59, 130, 246, 0.10)',
                color: 'var(--accent)',
              }}
            >
              松开以导入代码仓库文件夹
            </div>
          )}
          <div className="mb-2.5 flex items-center justify-between text-[12.5px] font-semibold">
            <span style={{ color: 'var(--text-1)' }}>导入本地项目路径（只读索引，绝不修改源码）</span>
            <span className="font-mono-code text-[11.5px] font-normal" style={{ color: 'var(--text-3)' }}>
              POST /api/repos/index
            </span>
          </div>

          <div className="flex flex-wrap gap-2.5">
            <div
              className="flex min-w-[300px] flex-1 items-center gap-2.5 rounded-[9px] px-3"
              style={{
                background: 'var(--surface-subtle)',
                border: '1px solid var(--border-strong)',
              }}
            >
              <Folder size={15} style={{ color: 'var(--text-3)' }} />
              <input
                data-testid="repo-path-input"
                type="text"
                value={rootPath}
                onChange={(e) => setRootPath(e.target.value)}
                placeholder="输入本机仓库绝对路径，例如 /path/to/your-project 或 C:\projects\my-app"
                className="h-10 w-full border-none bg-transparent font-mono-code text-[13px] outline-none"
                style={{ color: 'var(--text-1)' }}
              />
            </div>

            {isDesktop && (
              <button
                type="button"
                data-testid="browse-folder-btn"
                onClick={() => void handleBrowseFolder()}
                className="inline-flex h-[42px] items-center gap-1.5 rounded-[9px] px-3.5 text-[12.5px] font-medium cursor-pointer whitespace-nowrap"
                style={{
                  background: 'var(--surface-subtle)',
                  border: '1px solid var(--border-strong)',
                  color: 'var(--text-1)',
                }}
              >
                <FolderOpen size={14} />
                浏览文件夹
              </button>
            )}

            <div
              className="flex w-[190px] items-center rounded-[9px] px-3"
              style={{
                background: 'var(--surface-subtle)',
                border: '1px solid var(--border-strong)',
              }}
            >
              <input
                data-testid="repo-alias-input"
                type="text"
                value={alias}
                onChange={(e) => setAlias(e.target.value)}
                placeholder="项目别名（可选）"
                className="h-10 w-full border-none bg-transparent text-[12.5px] outline-none"
                style={{ color: 'var(--text-1)' }}
              />
            </div>

            <button
              ref={submitBtnRef}
              type="submit"
              data-testid="start-index-btn"
              disabled={submitting || !rootPath.trim()}
              className="inline-flex h-[42px] items-center gap-2 rounded-[9px] px-[18px] text-[13px] font-semibold transition-opacity cursor-pointer whitespace-nowrap disabled:opacity-50"
              style={{
                background: 'var(--text-1)',
                color: 'var(--surface)',
              }}
            >
              <Play size={13} fill="currentColor" />
              {submitting ? '正在提交...' : '解析并打开图谱'}
            </button>
          </div>

          {dropError && (
            <div
              data-testid="repo-drop-error"
              className="mt-3 rounded-[8px] px-3 py-2 text-[12px]"
              style={{
                background: 'var(--danger-soft)',
                border: '1px solid var(--danger-border)',
                color: 'var(--danger)',
              }}
            >
              {dropError}
            </div>
          )}

          {indexingError && (
            <div
              className="mt-3 rounded-[8px] px-3 py-2 text-[12px]"
              style={{
                background: 'var(--danger-soft)',
                border: '1px solid var(--danger-border)',
                color: 'var(--danger)',
              }}
            >
              索引失败：{indexingError}
            </div>
          )}

          <div
            className="mt-3.5 flex flex-wrap items-center justify-between gap-2 pt-3.5 text-[12px]"
            style={{
              borderTop: '1px solid var(--border)',
              color: 'var(--text-2)',
            }}
          >
            <div className="flex flex-wrap gap-1.5">
              {LANGUAGE_CHIPS.map((c) => (
                <span
                  key={c.label}
                  className="inline-flex items-center gap-1.5 rounded-[6px] px-2.5 py-[3px] text-[11.5px] font-medium"
                  style={{
                    background: 'var(--surface-subtle)',
                    border: '1px solid var(--border)',
                    color: 'var(--text-2)',
                  }}
                >
                  <span className="h-1.5 w-1.5 rounded-full" style={{ background: c.color }} />
                  {c.label}
                </span>
              ))}
            </div>
            <span>自动遵循 .gitignore · 跳过 node_modules / target / dist</span>
          </div>
        </form>

        {/* Live 4-Step Pipeline Progress Card */}
        {indexingStatus && (
          <div
            data-testid="pipeline-card"
            className="mb-7 rounded-[14px] px-[22px] py-[18px]"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border)',
              boxShadow: 'var(--shadow-xs)',
            }}
          >
            <div className="mb-3 flex items-center justify-between">
              <div className="flex items-center gap-2 text-[13px] font-semibold">
                <Activity size={14} style={{ color: 'var(--accent)' }} />
                <span>
                  {indexingStatus.status === 'ready'
                    ? `已完成依赖图谱构建：${indexingStatus.name}`
                    : indexingStatus.status === 'failed'
                      ? `索引失败：${indexingStatus.name}`
                      : `正在构建依赖图谱：${indexingStatus.name}`}
                </span>
              </div>
              <span className="font-mono-code text-[12px] font-semibold" style={{ color: 'var(--accent)' }}>
                {indexingStatus.progress}% · {formatDuration(indexingStatus.duration_ms)}
              </span>
            </div>

            <div
              className="mb-4 h-1 overflow-hidden rounded-full"
              style={{ background: 'var(--surface-hover)' }}
            >
              <div
                className="h-full rounded-full transition-all duration-300"
                style={{
                  width: `${indexingStatus.progress}%`,
                  background: indexingStatus.status === 'failed' ? 'var(--danger)' : 'var(--accent)',
                }}
              />
            </div>

            <div className="grid grid-cols-4 gap-3">
              {[
                {
                  key: 'scanning',
                  title: '1. 目录扫描',
                  desc: `保留 ${indexingStatus.scanned_files} 个源码文件，跳过构建缓存`,
                },
                {
                  key: 'parsing',
                  title: '2. AST 符号提取',
                  desc: `已解析 ${indexingStatus.parsed_files} / ${indexingStatus.scanned_files} 个文件`,
                },
                {
                  key: 'building_graph',
                  title: '3. 符号归并与分级',
                  desc: conf
                    ? `精确 ${Math.round((conf.exact / confTotal) * 100)}% · 推断 ${Math.round((conf.inferred / confTotal) * 100)}% · 启发 ${Math.round((conf.heuristic / confTotal) * 100)}%`
                    : '计算 exact / inferred / heuristic 置信度',
                },
                {
                  key: 'persisting',
                  title: '4. SQLite 索引落盘',
                  desc: `${indexingStatus.node_count} 节点 · ${indexingStatus.edge_count} 依赖边`,
                },
              ].map((step, idx) => {
                const isDone = currentStepIdx > idx || indexingStatus.status === 'ready';
                const isActive = currentStepIdx === idx && indexingStatus.status === 'indexing';
                return (
                  <div
                    key={step.key}
                    className="rounded-[9px] px-3 py-2.5"
                    style={{
                      background: isActive ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                      border: `1px solid ${isActive ? 'var(--accent-border)' : 'var(--border)'}`,
                    }}
                  >
                    <div className="flex items-center gap-1.5 text-[11.5px] font-semibold">
                      <span
                        className="h-1.5 w-1.5 rounded-full"
                        style={{
                          background: isDone
                            ? 'var(--ok)'
                            : isActive
                              ? 'var(--accent)'
                              : 'var(--text-3)',
                        }}
                      />
                      <span>{step.title}</span>
                    </div>
                    <div className="mt-1 text-[11.5px]" style={{ color: 'var(--text-2)' }}>
                      {step.desc}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Indexed Workspaces Section */}
        <div className="mb-3 flex items-center justify-between">
          <span className="text-[13px] font-semibold" style={{ color: 'var(--text-2)' }}>
            已索引的工作区（点击直接进入架构工作台）
          </span>
          <span className="text-[12px]" style={{ color: 'var(--text-3)' }}>
            共 {repos.length} 个本地仓库
          </span>
        </div>

        {repos.length === 0 ? (
          <div
            className="rounded-[13px] px-6 py-12 text-center"
            style={{
              background: 'var(--surface)',
              border: '1px dashed var(--border-strong)',
              color: 'var(--text-2)',
            }}
          >
            <div className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>
              尚未索引任何本地仓库
            </div>
            <p className="mt-1 text-[12.5px]" style={{ color: 'var(--text-3)' }}>
              在上方输入本地项目路径（如 <code>/path/to/your-project</code> 或内置示例仓 <code>backend/tests/fixtures/sample_polyglot</code>）开始静态解析。
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {repos.map((repo) => (
              <div
                key={repo.id}
                data-testid={`repo-card-${repo.id}`}
                onClick={() => repo.status === 'ready' && onOpenRepo(repo, 'graph')}
                className="group flex flex-col justify-between rounded-[13px] p-[18px] transition-all cursor-pointer"
                style={{
                  background: 'var(--surface)',
                  border: '1px solid var(--border)',
                  boxShadow: 'var(--shadow-xs)',
                }}
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div
                        className="truncate text-[14.5px] font-semibold tracking-[-0.01em]"
                        style={{ color: 'var(--text-1)' }}
                      >
                        {repo.name}
                      </div>
                      <div
                        title={repo.root_path}
                        className="mt-0.5 truncate font-mono-code text-[11px]"
                        style={{ color: 'var(--text-3)' }}
                      >
                        {repo.root_path}
                      </div>
                    </div>
                    <span
                      className="shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium"
                      style={{
                        background:
                          repo.status === 'ready'
                            ? 'var(--ok-soft)'
                            : repo.status === 'failed'
                              ? 'var(--danger-soft)'
                              : 'var(--accent-soft)',
                        color:
                          repo.status === 'ready'
                            ? 'var(--ok)'
                            : repo.status === 'failed'
                              ? 'var(--danger)'
                              : 'var(--accent)',
                        border: `1px solid ${
                          repo.status === 'ready'
                            ? 'var(--ok-border)'
                            : repo.status === 'failed'
                              ? 'var(--danger-border)'
                              : 'var(--accent-border)'
                        }`,
                      }}
                    >
                      {repo.status === 'ready'
                        ? formatDuration(repo.parse_duration_ms)
                        : repo.status === 'indexing'
                          ? '索引中'
                          : '失败'}
                    </span>
                  </div>

                  <p className="my-3 text-[12px] leading-[1.55]" style={{ color: 'var(--text-2)' }}>
                    {summarizeLanguages(repo.languages)} · 边数 {repo.edge_count.toLocaleString()}（exact{' '}
                    {repo.confidence_counts.exact} / inferred {repo.confidence_counts.inferred}）
                  </p>
                </div>

                <div>
                  <div
                    className="grid grid-cols-3 gap-2 pt-3"
                    style={{ borderTop: '1px solid var(--border)' }}
                  >
                    <div>
                      <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                        L1 模块
                      </div>
                      <div className="font-mono-code text-[13.5px] font-semibold">
                        {repo.l1_count.toLocaleString()}
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                        L2 文件
                      </div>
                      <div className="font-mono-code text-[13.5px] font-semibold">
                        {repo.l2_count.toLocaleString()}
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                        L3 符号
                      </div>
                      <div className="font-mono-code text-[13.5px] font-semibold">
                        {repo.l3_count.toLocaleString()}
                      </div>
                    </div>
                  </div>

                  <div className="mt-3 flex items-center justify-end gap-1.5 opacity-85 group-hover:opacity-100">
                    {onDownloadHtmlReport && repo.status === 'ready' && (
                      <button
                        type="button"
                        title="导出单文件离线交互报告 (.html)"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDownloadHtmlReport(repo.id);
                        }}
                        className="inline-flex items-center gap-1 rounded-[6px] px-2 py-1 text-[11px] font-medium cursor-pointer"
                        style={{
                          border: '1px solid var(--border)',
                          background: 'var(--surface-subtle)',
                          color: 'var(--text-2)',
                        }}
                      >
                        <Download size={11.5} />
                        离线报告
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        if (repo.status === 'ready') onOpenRepo(repo, 'impact');
                      }}
                      className="inline-flex items-center gap-1 rounded-[6px] px-2 py-1 text-[11px] font-medium cursor-pointer"
                      style={{
                        border: '1px solid var(--border)',
                        background: 'var(--surface-subtle)',
                        color: 'var(--text-2)',
                      }}
                    >
                      <Radar size={11.5} />
                      影响面
                    </button>
                    <button
                      type="button"
                      title="移除工作区索引（仅删本地缓存，不删源码）"
                      onClick={(e) => {
                        e.stopPropagation();
                        onDeleteRepo(repo.id);
                      }}
                      className="grid h-6 w-6 place-items-center rounded-[6px] cursor-pointer"
                      style={{
                        border: '1px solid var(--border)',
                        background: 'var(--surface-subtle)',
                        color: 'var(--text-3)',
                      }}
                    >
                      <Trash2 size={11.5} />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* V1.0 Multi-Repo Microservice Federation Section */}
        {repos.filter((r) => r.status === 'ready').length >= 2 && onCreateFederation && (
          <div
            data-testid="federation-section"
            className="mt-8 rounded-[14px] p-5"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border)',
              boxShadow: 'var(--shadow-sm)',
            }}
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="inline-flex items-center gap-2 text-[14px] font-bold" style={{ color: 'var(--text-1)' }}>
                  <Layers size={15} style={{ color: 'var(--accent)' }} />
                  跨仓库微服务联邦（Multi-Repo Workspace）
                </div>
                <p className="mt-0.5 text-[12px]" style={{ color: 'var(--text-2)' }}>
                  勾选 2 个及以上已索引仓库，自动按共享 SQL 表、跨仓 HTTP 路由与同名 RPC 契约缝合联合全景。
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {repos
                .filter((r) => r.status === 'ready')
                .map((r) => {
                  const checked = fedSelectedIds.includes(r.id);
                  return (
                    <button
                      key={`fed-pick-${r.id}`}
                      type="button"
                      data-testid={`fed-pick-${r.id}`}
                      onClick={() =>
                        setFedSelectedIds((prev) =>
                          prev.includes(r.id) ? prev.filter((x) => x !== r.id) : [...prev, r.id],
                        )
                      }
                      className="inline-flex items-center gap-1.5 rounded-[7px] px-2.5 py-1.5 text-[12px] font-medium cursor-pointer"
                      style={{
                        background: checked ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                        color: checked ? 'var(--accent)' : 'var(--text-2)',
                        border: `1px solid ${checked ? 'var(--accent-border)' : 'var(--border)'}`,
                      }}
                    >
                      <Network size={12} />
                      {r.name}
                    </button>
                  );
                })}

              <input
                type="text"
                value={fedName}
                onChange={(e) => setFedName(e.target.value)}
                placeholder="联合工作区名称（可选）"
                className="h-8 w-[190px] rounded-[7px] px-2.5 text-[12px] outline-none"
                style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border-strong)', color: 'var(--text-1)' }}
              />
              <button
                type="button"
                data-testid="create-federation-btn"
                disabled={fedSelectedIds.length < 2 || federationLoading}
                onClick={async () => {
                  const defaultNm = fedSelectedIds
                    .map((id) => repos.find((r) => r.id === id)?.name?.split(' ')[0] || id)
                    .join(' + ');
                  await onCreateFederation(fedName.trim() || defaultNm, fedSelectedIds);
                  setFedName('');
                }}
                className="inline-flex h-8 items-center gap-1.5 rounded-[7px] px-3 text-[12px] font-semibold cursor-pointer disabled:opacity-45"
                style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
              >
                {federationLoading ? <Loader2 size={12} className="animate-spin" /> : <Layers size={12} />}
                生成跨仓联邦全景
              </button>
            </div>

            {workspaces.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-2">
                {workspaces.map((ws) => (
                  <div
                    key={ws.id}
                    className="inline-flex items-center gap-1.5 rounded-[8px] px-2.5 py-1 text-[11.5px]"
                    style={{
                      background: activeFederation?.workspace.id === ws.id ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                      border: `1px solid ${activeFederation?.workspace.id === ws.id ? 'var(--accent-border)' : 'var(--border)'}`,
                    }}
                  >
                    <button
                      type="button"
                      onClick={() => onOpenFederation?.(ws.id)}
                      className="font-medium cursor-pointer"
                      style={{ color: 'var(--text-1)' }}
                    >
                      {ws.name} ({ws.repos.length} 仓)
                    </button>
                    {onDeleteFederation && (
                      <button
                        type="button"
                        onClick={() => void onDeleteFederation(ws.id)}
                        className="cursor-pointer"
                        style={{ color: 'var(--text-3)' }}
                      >
                        <Trash2 size={11} />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}

            {activeFederation && (
              <div
                data-testid="federation-result-panel"
                className="mt-4 rounded-[10px] p-4"
                style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
              >
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="text-[13px] font-bold" style={{ color: 'var(--text-1)' }}>
                    联邦视图：{activeFederation.workspace.name}
                  </div>
                  <div className="flex items-center gap-2 font-mono-code text-[11px]">
                    <span className="rounded px-2 py-0.5" style={{ background: 'var(--warn-soft)', color: 'var(--warn)' }}>
                      共享 SQL 表 {activeFederation.stats.shared_tables}
                    </span>
                    <span className="rounded px-2 py-0.5" style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}>
                      跨仓 HTTP {activeFederation.stats.cross_http}
                    </span>
                    <span className="rounded px-2 py-0.5" style={{ background: 'var(--ok-soft)', color: 'var(--ok)' }}>
                      共享 RPC 契约 {activeFederation.stats.cross_rpc}
                    </span>
                  </div>
                </div>

                {activeFederation.contracts.length === 0 ? (
                  <div className="text-[12px]" style={{ color: 'var(--text-3)' }}>
                    所选仓库之间暂未检测到同名共享 SQL 表、跨仓 HTTP 或同名 RPC 契约（彼此为完全独立系统）。
                  </div>
                ) : (
                  <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                    {activeFederation.contracts.slice(0, 8).map((c, idx) => (
                      <div
                        key={idx}
                        className="rounded-[8px] p-2.5 text-[11.5px]"
                        style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
                      >
                        <div className="flex items-center gap-1.5 font-semibold" style={{ color: 'var(--text-1)' }}>
                          {c.kind === 'SHARED_TABLE' ? (
                            <Database size={12} style={{ color: 'var(--warn)' }} />
                          ) : (
                            <Network size={12} style={{ color: 'var(--accent)' }} />
                          )}
                          {c.title}
                        </div>
                        <div className="mt-0.5 text-[11px]" style={{ color: 'var(--text-2)' }}>
                          {c.detail}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
