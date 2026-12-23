import {
  ArrowRight,
  BookOpen,
  Compass,
  Cpu,
  Database,
  Download,
  FileCode2,
  Layers,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import type {
  AnnotateResponse,
  CodeCallLink,
  EvidenceCitation,
  SourceFileResponse,
  TourItem,
  WikiResponse,
} from '../types/atlas';
import { CodeViewer } from './CodeViewer';

interface ArchitectureWikiViewProps {
  wiki: WikiResponse | null;
  repoRootPath?: string | null;
  loading: boolean;
  tours: TourItem[];
  onRefreshWiki: () => void;
  onExportHtmlReport?: () => void;
  onJumpToFile: (path: string, startLine?: number, endLine?: number) => void;
  onJumpToModule: (moduleId: string) => void;
  onJumpToTable: (tableId: string) => void;
  onStartTour: (tour: TourItem) => void;
  source: SourceFileResponse | null;
  sourceLoading: boolean;
  sourceError: string | null;
  annotationsEnabled: boolean;
  annotationsLoading: boolean;
  annotationData: AnnotateResponse | null;
  onToggleAnnotations: () => void;
  onTraceCallLink: (link: CodeCallLink) => void;
}

const TOC_ITEMS = [
  { id: 'wiki-overview', label: '1. 项目架构总览' },
  { id: 'wiki-tours', label: '2. 推荐端到端主链路' },
  { id: 'wiki-subsystems', label: '3. 子系统职责矩阵' },
  { id: 'wiki-data', label: '4. 核心数据模型与缓存' },
  { id: 'wiki-mechanisms', label: '5. 关键工程机制锚点' },
  { id: 'wiki-mustread', label: '6. 新人必读源码清单' },
];

export function ArchitectureWikiView({
  wiki,
  repoRootPath,
  loading,
  tours,
  onRefreshWiki,
  onExportHtmlReport,
  onJumpToFile,
  onJumpToModule,
  onJumpToTable,
  onStartTour,
  source,
  sourceLoading,
  sourceError,
  annotationsEnabled,
  annotationsLoading,
  annotationData,
  onToggleAnnotations,
  onTraceCallLink,
}: ArchitectureWikiViewProps) {
  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <section className="flex flex-1 min-h-0 overflow-hidden" data-testid="architecture-wiki-view">
      {/* Left Sticky TOC */}
      <aside
        className="hidden w-[224px] shrink-0 flex-col lg:flex"
        style={{ background: 'var(--surface)', borderRight: '1px solid var(--border)' }}
      >
        <div className="p-3.5" style={{ borderBottom: '1px solid var(--border)' }}>
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold">
              <BookOpen size={13.5} style={{ color: 'var(--accent)' }} />
              Living Architecture Wiki
            </span>
            <button
              type="button"
              title="强制刷新项目架构百科"
              onClick={onRefreshWiki}
              className="cursor-pointer"
              style={{ color: 'var(--text-3)' }}
            >
              <RefreshCw size={12.5} className={loading ? 'animate-spin' : ''} />
            </button>
          </div>
          <div className="mt-1 text-[11px]" style={{ color: 'var(--text-3)' }}>
            全栈 AST 证据直链 · 零幻觉行号校验
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto p-2.5">
          {TOC_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => scrollToSection(item.id)}
              className="flex w-full items-center rounded-[7px] px-2.5 py-1.5 text-left text-[12px] transition-colors cursor-pointer hover:bg-[var(--surface-hover)]"
              style={{ color: 'var(--text-2)' }}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </aside>

      {/* Center Handbook Reading Area */}
      <main className="studio-dot-grid flex-1 overflow-y-auto p-6">
        {loading && !wiki ? (
          <div className="flex h-full items-center justify-center gap-2 text-[13px]" style={{ color: 'var(--text-2)' }}>
            <Loader2 size={16} className="animate-spin" />
            正在基于静态全栈图谱编制 Living Architecture Wiki...
          </div>
        ) : !wiki ? (
          <div className="mx-auto max-w-[760px] rounded-[12px] p-10 text-center" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
            暂无架构百科数据，请先选择或导入一个本地代码仓。
          </div>
        ) : (
          <div className="mx-auto max-w-[820px] space-y-5 pb-12">
            {/* 1. Executive Overview & Tech Stack Radar */}
            <article
              id="wiki-overview"
              className="rounded-[12px] p-5"
              style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-sm)' }}
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h1 className="text-[18px] font-bold tracking-[-0.02em]" style={{ color: 'var(--text-1)' }}>
                      {wiki.repo_name} · 项目活体架构百科
                    </h1>
                    <span
                      className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10.5px] font-medium"
                      style={{
                        background: wiki.source === 'llm' ? 'var(--accent-soft)' : 'var(--ok-soft)',
                        color: wiki.source === 'llm' ? 'var(--accent)' : 'var(--ok)',
                        border: `1px solid ${wiki.source === 'llm' ? 'var(--accent-border)' : 'var(--ok-border)'}`,
                      }}
                    >
                      <ShieldCheck size={11} />
                      {wiki.source === 'llm' ? `AI 精编 (${wiki.model})` : '确定性全栈静态编纂'}
                    </span>
                  </div>
                  <div className="mt-1 font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
                    {wiki.root_path}
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  {onExportHtmlReport && (
                    <button
                      type="button"
                      onClick={onExportHtmlReport}
                      className="inline-flex items-center gap-1 rounded-[7px] px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer"
                      style={{ background: 'var(--text-1)', color: 'var(--surface)' }}
                    >
                      <Download size={12} />
                      导出离线 HTML 报告
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={onRefreshWiki}
                    className="inline-flex items-center gap-1 rounded-[7px] px-2.5 py-1 text-[11.5px] font-medium cursor-pointer"
                    style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
                  >
                    <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
                    重新编纂
                  </button>
                </div>
              </div>

              <p className="mt-3.5 text-[13px] leading-[1.75]" style={{ color: 'var(--text-2)' }}>
                {wiki.overview}
              </p>

              {/* Tech Stack Tags */}
              {wiki.tech_stack.length > 0 && (
                <div className="mt-3.5 flex flex-wrap gap-1.5">
                  {wiki.tech_stack.map((tag) => (
                    <span
                      key={tag}
                      className="rounded-[6px] px-2 py-0.5 text-[11px] font-medium"
                      style={{ background: 'var(--accent-soft)', color: 'var(--accent)', border: '1px solid var(--accent-border)' }}
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              )}

              {/* KPI Grid */}
              <div className="mt-4 grid grid-cols-3 gap-2.5 sm:grid-cols-6">
                {[
                  { label: '业务域模块', val: wiki.stats.modules },
                  { label: '源码文件', val: wiki.stats.files },
                  { label: '对外接口', val: wiki.stats.endpoints },
                  { label: 'SQL 数据表', val: wiki.stats.tables },
                  { label: 'Redis 原语', val: wiki.stats.caches },
                  { label: '健康评分', val: `${wiki.stats.health_score}` },
                ].map((k) => (
                  <div
                    key={k.label}
                    className="rounded-[9px] px-2.5 py-2"
                    style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                  >
                    <div className="text-[10.5px]" style={{ color: 'var(--text-3)' }}>{k.label}</div>
                    <div className="mt-0.5 font-mono-code text-[15px] font-bold" style={{ color: 'var(--text-1)' }}>
                      {k.val}
                    </div>
                  </div>
                ))}
              </div>
            </article>

            {/* 2. Quick-Launch Guided End-to-End Business Tours */}
            {tours.length > 0 && (
              <article
                id="wiki-tours"
                className="rounded-[12px] p-5"
                style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)' }}
              >
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="inline-flex items-center gap-2 text-[14px] font-bold" style={{ color: 'var(--text-1)' }}>
                    <Compass size={15} style={{ color: 'var(--accent)' }} />
                    核心端到端主链路导览（一键跟车看懂业务）
                  </h2>
                  <span className="text-[11px]" style={{ color: 'var(--text-3)' }}>
                    点击进入交互式泳道图 / 时序图跟车
                  </span>
                </div>
                <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
                  {tours.slice(0, 4).map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      data-testid={`wiki-tour-${t.id}`}
                      onClick={() => onStartTour(t)}
                      className="flex flex-col justify-between rounded-[10px] p-3 text-left transition-all cursor-pointer hover:border-[var(--accent)]"
                      style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[12.5px] font-semibold" style={{ color: 'var(--text-1)' }}>
                            {t.title}
                          </span>
                          <span
                            className="shrink-0 rounded px-1.5 py-px font-mono-code text-[10px] font-semibold"
                            style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                          >
                            {t.steps.length} 步
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-2 text-[11.5px]" style={{ color: 'var(--text-2)' }}>
                          {t.description}
                        </p>
                      </div>
                      <div className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium" style={{ color: 'var(--accent)' }}>
                        启动交互导览 <ArrowRight size={11.5} />
                      </div>
                    </button>
                  ))}
                </div>
              </article>
            )}

            {/* 3. Subsystem Responsibility Matrix */}
            <article
              id="wiki-subsystems"
              className="rounded-[12px] p-5"
              style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)' }}
            >
              <h2 className="mb-3 inline-flex items-center gap-2 text-[14px] font-bold" style={{ color: 'var(--text-1)' }}>
                <Layers size={15} style={{ color: 'var(--accent)' }} />
                子系统职责矩阵 ({wiki.subsystems.length} 个业务域)
              </h2>
              <div className="space-y-2.5">
                {wiki.subsystems.map((sub) => (
                  <div
                    key={sub.id}
                    className="rounded-[10px] p-3.5"
                    style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono-code text-[13px] font-semibold" style={{ color: 'var(--text-1)' }}>
                          {sub.name}
                        </span>
                        <span
                          className="rounded px-1.5 py-px font-mono-code text-[10px]"
                          style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text-3)' }}
                        >
                          {sub.language.toUpperCase()} · {sub.file_count} 文件 · {sub.loc.toLocaleString()} 行
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => onJumpToModule(sub.id)}
                        className="rounded-[6px] px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                        style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', color: 'var(--text-1)' }}
                      >
                        下钻 L2 文件图 →
                      </button>
                    </div>
                    <p className="mt-1.5 text-[12px]" style={{ color: 'var(--text-2)' }}>
                      {sub.summary}
                    </p>
                    {sub.key_files.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {sub.key_files.map((kf: EvidenceCitation, idx: number) => (
                          <button
                            key={`${sub.id}-kf-${idx}`}
                            type="button"
                            onClick={() => onJumpToFile(kf.path, kf.start_line, kf.end_line)}
                            className="rounded-[5px] px-2 py-0.5 font-mono-code text-[11px] cursor-pointer"
                            style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--accent)' }}
                          >
                            {kf.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </article>

            {/* 4. Core Data Model & Cache */}
            {wiki.top_tables.length > 0 && (
              <article
                id="wiki-data"
                className="rounded-[12px] p-5"
                style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)' }}
              >
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="inline-flex items-center gap-2 text-[14px] font-bold" style={{ color: 'var(--text-1)' }}>
                    <Database size={15} style={{ color: 'var(--warn)' }} />
                    核心 SQL 数据表与 Redis 缓存资产（点击追踪读写血缘）
                  </h2>
                </div>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {wiki.top_tables.map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => onJumpToTable(t.id)}
                      className="flex items-center justify-between gap-2 rounded-[9px] px-3 py-2 text-left transition-all cursor-pointer hover:border-[var(--accent)]"
                      style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                    >
                      <span className="inline-flex min-w-0 items-center gap-1.5 font-mono-code text-[12px] font-medium" style={{ color: 'var(--text-1)' }}>
                        {t.kind === 'table' ? (
                          <Database size={12.5} style={{ color: 'var(--warn)' }} className="shrink-0" />
                        ) : (
                          <Cpu size={12.5} style={{ color: 'var(--ok)' }} className="shrink-0" />
                        )}
                        <span className="truncate">{t.name}</span>
                      </span>
                      <span className="shrink-0 font-mono-code text-[10px]" style={{ color: 'var(--text-3)' }}>
                        W{t.writers_count}/R{t.readers_count}
                      </span>
                    </button>
                  ))}
                </div>
              </article>
            )}

            {/* 5. Key Engineering Mechanisms with Verified Citations */}
            {wiki.mechanisms.length > 0 && (
              <article
                id="wiki-mechanisms"
                className="rounded-[12px] p-5"
                style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)' }}
              >
                <h2 className="mb-3 inline-flex items-center gap-2 text-[14px] font-bold" style={{ color: 'var(--text-1)' }}>
                  <Sparkles size={15} style={{ color: 'var(--accent)' }} />
                  关键工程机制与源码防线锚点
                </h2>
                <div className="space-y-3">
                  {wiki.mechanisms.map((m) => (
                    <div
                      key={m.id}
                      className="rounded-[10px] p-3.5"
                      style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[13px] font-semibold" style={{ color: 'var(--text-1)' }}>
                          {m.title}
                        </span>
                        <span className="font-mono-code text-[11px]" style={{ color: 'var(--text-3)' }}>
                          命中 {m.hit_count} 处源码符号
                        </span>
                      </div>
                      <p className="mt-1 text-[12px]" style={{ color: 'var(--text-2)' }}>
                        {m.description}
                      </p>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {m.citations.map((cit, idx) => (
                          <button
                            key={`${m.id}-c-${idx}`}
                            type="button"
                            data-testid="wiki-citation-btn"
                            onClick={() => onJumpToFile(cit.path, cit.start_line, cit.end_line)}
                            className="rounded-[6px] px-2 py-0.5 font-mono-code text-[11px] cursor-pointer"
                            style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--accent)' }}
                          >
                            {cit.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </article>
            )}

            {/* 6. Top Must-Read Onboarding Files */}
            <article
              id="wiki-mustread"
              className="rounded-[12px] p-5"
              style={{ background: 'var(--surface)', border: '1px solid var(--border)', boxShadow: 'var(--shadow-xs)' }}
            >
              <h2 className="mb-3 inline-flex items-center gap-2 text-[14px] font-bold" style={{ color: 'var(--text-1)' }}>
                <FileCode2 size={15} style={{ color: 'var(--ok)' }} />
                新人接手必读 Top {wiki.must_read_files.length} 核心文件
              </h2>
              <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                {wiki.must_read_files.map((f) => (
                  <button
                    key={f.node_id}
                    type="button"
                    onClick={() => onJumpToFile(f.path, 1, 45)}
                    className="flex w-full items-center justify-between gap-3 py-2.5 text-left transition-colors cursor-pointer hover:bg-[var(--surface-hover)] px-2 rounded-[6px]"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span
                        className="grid h-5 w-5 shrink-0 place-items-center rounded-full font-mono-code text-[10.5px] font-bold"
                        style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                      >
                        {f.rank}
                      </span>
                      <div className="min-w-0">
                        <div className="truncate font-mono-code text-[12px] font-semibold" style={{ color: 'var(--text-1)' }}>
                          {f.name}
                        </div>
                        <div className="truncate font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                          {f.path}
                        </div>
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <span
                        className="rounded px-1.5 py-px text-[10.5px]"
                        style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
                      >
                        {f.role}
                      </span>
                      <span className="font-mono-code text-[10.5px]" style={{ color: 'var(--text-3)' }}>
                        入度 {f.in_degree} · {f.loc}行
                      </span>
                    </div>
                  </button>
                ))}
              </div>
            </article>
          </div>
        )}
      </main>

      {/* Right Persistent Verified Source Reader */}
      <aside
        className="flex w-[430px] shrink-0 flex-col"
        style={{ background: 'var(--surface)', borderLeft: '1px solid var(--border)' }}
      >
        <div
          className="flex h-11 shrink-0 items-center justify-between px-3.5 text-[12.5px] font-semibold"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <span>百科引文源码核验</span>
          <span className="font-mono-code text-[11px] font-normal" style={{ color: 'var(--text-3)' }}>
            点击左侧任意锚点即可定位
          </span>
        </div>
        <div className="flex flex-1 flex-col gap-3 overflow-y-auto p-3.5">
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
            maxHeight="640px"
          />
        </div>
      </aside>
    </section>
  );
}
