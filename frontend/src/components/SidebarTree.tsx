import { useEffect, useRef, useState } from 'react';
import {
  Code2,
  Compass,
  FileCode2,
  Folder,
  Layers,
  Play,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';
import { atlasApi } from '../api/client';
import type { AtlasNode, GraphLevel, TourItem } from '../types/atlas';

interface SidebarTreeProps {
  repoId: string;
  l1Modules: AtlasNode[];
  tours: TourItem[];
  toursLoading: boolean;
  activeTourId: string | null;
  currentLevel: GraphLevel;
  currentNodes: AtlasNode[];
  selectedNodeId: string | null;
  activeModuleId: string | null;
  onSelectModule: (moduleNode: AtlasNode) => void;
  onSelectNode: (node: AtlasNode) => void;
  onJumpToSearchResult: (node: AtlasNode) => void;
  onStartTour: (tour: TourItem) => void;
  onRefreshTours: () => void;
}

export function SidebarTree({
  repoId,
  l1Modules,
  tours,
  toursLoading,
  activeTourId,
  currentLevel,
  currentNodes,
  selectedNodeId,
  activeModuleId,
  onSelectModule,
  onSelectNode,
  onJumpToSearchResult,
  onStartTour,
  onRefreshTours,
}: SidebarTreeProps) {
  const [sideTab, setSideTab] = useState<'tours' | 'modules'>('modules');
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<AtlasNode[]>([]);
  const [searching, setSearching] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults([]);
      setSearching(false);
      return;
    }
    let cancelled = false;
    setSearching(true);
    const timer = window.setTimeout(async () => {
      try {
        const res = await atlasApi.search(repoId, trimmed, 25);
        if (!cancelled) setResults(res.items);
      } catch {
        if (!cancelled) setResults([]);
      } finally {
        if (!cancelled) setSearching(false);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [repoId, query]);

  const showSearchDropdown = query.trim().length > 0;

  return (
    <aside
      className="flex w-[262px] shrink-0 flex-col"
      style={{
        background: 'var(--surface)',
        borderRight: '1px solid var(--border)',
      }}
    >
      {/* Search + Mode Switcher */}
      <div className="space-y-2 p-3" style={{ borderBottom: '1px solid var(--border)' }}>
        <div
          className="flex h-8 items-center gap-1.5 rounded-[8px] px-2.5"
          style={{
            background: 'var(--surface-subtle)',
            border: '1px solid var(--border)',
            color: 'var(--text-3)',
          }}
        >
          <Search size={13} />
          <input
            ref={inputRef}
            data-testid="global-search-input"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索模块、文件、符号或表..."
            className="w-full border-none bg-transparent text-[12px] outline-none"
            style={{ color: 'var(--text-1)' }}
          />
          {query ? (
            <button
              type="button"
              onClick={() => setQuery('')}
              className="cursor-pointer"
              style={{ color: 'var(--text-3)' }}
            >
              <X size={12} />
            </button>
          ) : (
            <span
              className="rounded px-1 font-mono-code text-[10px]"
              style={{
                border: '1px solid var(--border)',
                background: 'var(--surface)',
                color: 'var(--text-3)',
              }}
            >
              ⌘K
            </span>
          )}
        </div>

        <div
          className="grid grid-cols-2 gap-1 rounded-[8px] p-0.5"
          style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
        >
          <button
            type="button"
            data-testid="sidebar-tab-tours"
            onClick={() => setSideTab('tours')}
            className="inline-flex items-center justify-center gap-1 rounded-[6px] py-1 text-[11.5px] font-medium cursor-pointer"
            style={{
              background: sideTab === 'tours' ? 'var(--surface)' : 'transparent',
              color: sideTab === 'tours' ? 'var(--text-1)' : 'var(--text-2)',
              boxShadow: sideTab === 'tours' ? 'var(--shadow-xs)' : 'none',
            }}
          >
            <Compass size={12} />
            主链路导览 ({tours.length})
          </button>
          <button
            type="button"
            data-testid="sidebar-tab-modules"
            onClick={() => setSideTab('modules')}
            className="inline-flex items-center justify-center gap-1 rounded-[6px] py-1 text-[11.5px] font-medium cursor-pointer"
            style={{
              background: sideTab === 'modules' ? 'var(--surface)' : 'transparent',
              color: sideTab === 'modules' ? 'var(--text-1)' : 'var(--text-2)',
              boxShadow: sideTab === 'modules' ? 'var(--shadow-xs)' : 'none',
            }}
          >
            <Layers size={12} />
            模块树 ({l1Modules.length})
          </button>
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 overflow-y-auto px-2 py-2.5">
        {showSearchDropdown ? (
          <div>
            <div
              className="flex items-center justify-between px-2.5 pb-1.5 pt-1 text-[11px] font-semibold"
              style={{ color: 'var(--text-3)' }}
            >
              <span>全局搜索结果</span>
              <span>{searching ? '...' : results.length}</span>
            </div>
            {results.length === 0 && !searching ? (
              <div className="px-2.5 py-4 text-[12px]" style={{ color: 'var(--text-3)' }}>
                未找到匹配的模块、符号或数据表
              </div>
            ) : (
              results.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  data-testid={`search-result-${item.id}`}
                  onClick={() => {
                    onJumpToSearchResult(item);
                    setQuery('');
                  }}
                  className="mb-0.5 flex w-full items-center justify-between gap-2 rounded-[7px] px-2.5 py-1.5 text-left text-[12px] transition-colors cursor-pointer"
                  style={{ color: 'var(--text-2)' }}
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium" style={{ color: 'var(--text-1)' }}>
                      {item.name}
                    </div>
                    <div className="truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                      {item.file_path
                        ? `${item.file_path}${item.start_line ? `:${item.start_line}` : ''}`
                        : item.qualified_name}
                    </div>
                  </div>
                  <span
                    className="shrink-0 rounded px-1.5 py-px font-mono-code text-[10px]"
                    style={{
                      background: 'var(--surface-subtle)',
                      border: '1px solid var(--border)',
                      color: 'var(--text-3)',
                    }}
                  >
                    {item.kind === 'table' ? 'SQL' : item.kind === 'cache' ? 'RDS' : item.level.slice(0, 2)}
                  </span>
                </button>
              ))
            )}
          </div>
        ) : sideTab === 'tours' ? (
          <div className="space-y-2 px-1">
            <div className="flex items-center justify-between px-1.5 py-0.5 text-[11px] font-semibold" style={{ color: 'var(--text-3)' }}>
              <span>自动发现核心业务主链路</span>
              <button
                type="button"
                title="重新提炼主链路导览"
                onClick={onRefreshTours}
                className="cursor-pointer"
                style={{ color: 'var(--text-3)' }}
              >
                <RefreshCw size={11.5} className={toursLoading ? 'animate-spin' : ''} />
              </button>
            </div>

            {tours.length === 0 ? (
              <div className="rounded-[9px] p-3 text-[12px]" style={{ background: 'var(--surface-subtle)', color: 'var(--text-3)' }}>
                {toursLoading ? '正在拓扑分析核心业务主链路...' : '当前仓库暂未检测到跨层主链路'}
              </div>
            ) : (
              tours.map((t) => {
                const active = activeTourId === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    data-testid={`tour-card-${t.id}`}
                    onClick={() => onStartTour(t)}
                    className="w-full rounded-[9px] p-2.5 text-left transition-all cursor-pointer"
                    style={{
                      background: active ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                      border: `1px solid ${active ? 'var(--accent-border)' : 'var(--border)'}`,
                    }}
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <span
                        className="text-[12px] font-semibold leading-snug"
                        style={{ color: active ? 'var(--accent)' : 'var(--text-1)' }}
                      >
                        {t.title}
                      </span>
                      <Play size={11.5} className="mt-0.5 shrink-0" style={{ color: 'var(--accent)' }} />
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-[1.5]" style={{ color: 'var(--text-2)' }}>
                      {t.description}
                    </p>
                    <div className="mt-1.5 flex items-center justify-between font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
                      <span>{t.steps.length} 步导览</span>
                      <span>{t.source === 'llm' ? 'LLM 润色' : '拓扑提取'}</span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        ) : (
          <>
            <div
              className="flex items-center justify-between px-2.5 pb-1 pt-1 text-[11px] font-semibold"
              style={{ color: 'var(--text-3)' }}
            >
              <span>顶层业务域 (L1)</span>
              <span>{l1Modules.length}</span>
            </div>
            {l1Modules.map((mod) => {
              const isActive = activeModuleId === mod.id || selectedNodeId === mod.id;
              const fileCount = Number(mod.metadata?.file_count ?? 0);
              return (
                <button
                  key={mod.id}
                  type="button"
                  onClick={() => onSelectModule(mod)}
                  className="mb-px flex w-full items-center justify-between gap-2 rounded-[7px] px-2.5 py-1.5 text-left text-[12.5px] transition-colors cursor-pointer"
                  style={{
                    background: isActive ? 'var(--accent-soft)' : 'transparent',
                    color: isActive ? 'var(--accent)' : 'var(--text-2)',
                    fontWeight: isActive ? 600 : 400,
                  }}
                >
                  <span className="flex min-w-0 items-center gap-1.5">
                    {isActive ? <Layers size={13} className="shrink-0" /> : <Folder size={13} className="shrink-0" />}
                    <span className="truncate">{mod.name}</span>
                  </span>
                  <span className="shrink-0 font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
                    {fileCount}
                  </span>
                </button>
              );
            })}

            {currentLevel !== 'L1' && (
              <>
                <div
                  className="mt-3 flex items-center justify-between px-2.5 pb-1 pt-2 text-[11px] font-semibold"
                  style={{ color: 'var(--text-3)' }}
                >
                  <span>{currentLevel === 'L2' ? '当前模块文件 (L2)' : '当前链路节点 (L3)'}</span>
                  <span>{currentNodes.length}</span>
                </div>
                {currentNodes.map((n) => {
                  const isActive = selectedNodeId === n.id;
                  return (
                    <button
                      key={n.id}
                      type="button"
                      onClick={() => onSelectNode(n)}
                      className="mb-px flex w-full items-center justify-between gap-2 rounded-[7px] px-2.5 py-1.5 text-left text-[12.5px] transition-colors cursor-pointer"
                      style={{
                        background: isActive ? 'var(--accent-soft)' : 'transparent',
                        color: isActive ? 'var(--accent)' : 'var(--text-2)',
                        fontWeight: isActive ? 600 : 400,
                      }}
                    >
                      <span className="flex min-w-0 items-center gap-1.5">
                        {currentLevel === 'L2' ? (
                          <FileCode2 size={13} className="shrink-0" />
                        ) : (
                          <Code2 size={13} className="shrink-0" />
                        )}
                        <span className="truncate">{n.name}</span>
                      </span>
                      <span className="shrink-0 font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
                        {n.kind === 'table'
                          ? 'SQL'
                          : n.kind === 'cache'
                            ? 'RDS'
                            : n.start_line
                              ? `:${n.start_line}`
                              : `${n.loc}L`}
                      </span>
                    </button>
                  );
                })}
              </>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
