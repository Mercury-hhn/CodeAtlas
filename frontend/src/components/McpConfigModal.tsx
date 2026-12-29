import { useMemo, useState } from 'react';
import { Check, Copy, Terminal, X } from 'lucide-react';
import { getDesktopRuntimeInfo } from '../desktop/bridge';

interface McpConfigModalProps {
  open: boolean;
  onClose: () => void;
}

type ClientTab = 'cursor' | 'claude' | 'codex';

export function buildMcpSnippets(engineExePath: string, dbPath: string) {
  const args = ['mcp', '--db-path', dbPath];
  const jsonConfig = JSON.stringify(
    {
      mcpServers: {
        codeatlas: {
          command: engineExePath,
          args,
        },
      },
    },
    null,
    2,
  );
  const claudeCli = `claude mcp add codeatlas -- ${JSON.stringify(engineExePath)} mcp --db-path ${JSON.stringify(dbPath)}`;
  const codexToml = [
    '[mcp_servers.codeatlas]',
    `command = ${JSON.stringify(engineExePath)}`,
    `args = [${args.map((a) => JSON.stringify(a)).join(', ')}]`,
  ].join('\n');

  return { jsonConfig, claudeCli, codexToml };
}

async function copyWithFallback(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fallback below
  }
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.focus();
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  } catch {
    return false;
  }
}

export function McpConfigModal({ open, onClose }: McpConfigModalProps) {
  const [tab, setTab] = useState<ClientTab>('cursor');
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const runtime = getDesktopRuntimeInfo();
  const engineExePath = runtime?.engine_exe_path || 'codeatlas-engine.exe';
  const dbPath = runtime?.db_path || '%APPDATA%\\CodeAtlas\\codeatlas.db';

  const snippets = useMemo(() => buildMcpSnippets(engineExePath, dbPath), [engineExePath, dbPath]);

  if (!open) return null;

  const handleCopy = async (key: string, text: string) => {
    const ok = await copyWithFallback(text);
    if (ok) {
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((cur) => (cur === key ? null : cur)), 2000);
    }
  };

  return (
    <div
      data-testid="mcp-config-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 px-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[640px] rounded-[14px] p-5"
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          boxShadow: 'var(--shadow-md)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2 pb-3" style={{ borderBottom: '1px solid var(--border)' }}>
          <div className="flex items-center gap-2">
            <Terminal size={16} style={{ color: 'var(--accent)' }} />
            <h2 className="text-[15px] font-semibold" style={{ color: 'var(--text-1)' }}>
              连接 AI 编码客户端（本地 MCP）
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭弹窗"
            className="grid h-7 w-7 place-items-center rounded-[7px] cursor-pointer"
            style={{ color: 'var(--text-3)' }}
          >
            <X size={15} />
          </button>
        </div>

        <p className="mt-3 text-[12px] leading-[1.6]" style={{ color: 'var(--text-2)' }}>
          复用桌面版内置引擎，零 Python 依赖即可让 Cursor、Claude Code 或 Codex 直接查询本地代码图谱与影响面。
        </p>

        {/* Client Tabs */}
        <div
          className="mt-3 inline-flex items-center gap-1 rounded-[8px] p-[3px]"
          style={{ background: 'var(--surface-subtle)', border: '1px solid var(--border)' }}
        >
          {(
            [
              { key: 'cursor', label: 'Cursor' },
              { key: 'claude', label: 'Claude Code' },
              { key: 'codex', label: 'Codex' },
            ] as const
          ).map((item) => {
            const active = tab === item.key;
            return (
              <button
                key={item.key}
                type="button"
                data-testid={`mcp-tab-${item.key}`}
                onClick={() => setTab(item.key)}
                className="rounded-[6px] px-3 py-1 text-[12px] cursor-pointer"
                style={{
                  background: active ? 'var(--surface)' : 'transparent',
                  color: active ? 'var(--text-1)' : 'var(--text-2)',
                  fontWeight: active ? 600 : 500,
                  boxShadow: active ? 'var(--shadow-xs)' : 'none',
                }}
              >
                {item.label}
              </button>
            );
          })}
        </div>

        {/* Snippet Panel */}
        <div className="mt-3 space-y-3">
          {tab === 'cursor' && (
            <div>
              <div className="mb-1.5 flex items-center justify-between text-[11.5px]" style={{ color: 'var(--text-2)' }}>
                <span>
                  粘贴至 <code className="font-mono-code">~/.cursor/mcp.json</code>
                </span>
                <button
                  type="button"
                  data-testid="mcp-copy-cursor-btn"
                  onClick={() => void handleCopy('cursor', snippets.jsonConfig)}
                  className="inline-flex items-center gap-1 rounded-[6px] px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                  style={{
                    background: 'var(--accent-soft)',
                    color: 'var(--accent)',
                    border: '1px solid var(--accent-border)',
                  }}
                >
                  {copiedKey === 'cursor' ? <Check size={12} /> : <Copy size={12} />}
                  {copiedKey === 'cursor' ? '已复制' : '复制 JSON'}
                </button>
              </div>
              <pre
                data-testid="mcp-snippet-cursor"
                className="max-h-[220px] overflow-auto rounded-[9px] p-3 font-mono-code text-[11.5px] leading-[1.5]"
                style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
              >
                {snippets.jsonConfig}
              </pre>
            </div>
          )}

          {tab === 'claude' && (
            <>
              <div>
                <div className="mb-1.5 flex items-center justify-between text-[11.5px]" style={{ color: 'var(--text-2)' }}>
                  <span>一行 CLI 命令注册</span>
                  <button
                    type="button"
                    data-testid="mcp-copy-claude-cli-btn"
                    onClick={() => void handleCopy('claude-cli', snippets.claudeCli)}
                    className="inline-flex items-center gap-1 rounded-[6px] px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                    style={{
                      background: 'var(--accent-soft)',
                      color: 'var(--accent)',
                      border: '1px solid var(--accent-border)',
                    }}
                  >
                    {copiedKey === 'claude-cli' ? <Check size={12} /> : <Copy size={12} />}
                    {copiedKey === 'claude-cli' ? '已复制' : '复制命令'}
                  </button>
                </div>
                <pre
                  data-testid="mcp-snippet-claude-cli"
                  className="overflow-auto rounded-[9px] p-3 font-mono-code text-[11.5px] leading-[1.5]"
                  style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
                >
                  {snippets.claudeCli}
                </pre>
              </div>
              <div>
                <div className="mb-1.5 flex items-center justify-between text-[11.5px]" style={{ color: 'var(--text-2)' }}>
                  <span>或粘贴标准 JSON 配置</span>
                  <button
                    type="button"
                    onClick={() => void handleCopy('claude-json', snippets.jsonConfig)}
                    className="inline-flex items-center gap-1 rounded-[6px] px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                    style={{
                      background: 'var(--surface-subtle)',
                      color: 'var(--text-2)',
                      border: '1px solid var(--border)',
                    }}
                  >
                    {copiedKey === 'claude-json' ? <Check size={12} /> : <Copy size={12} />}
                    {copiedKey === 'claude-json' ? '已复制' : '复制 JSON'}
                  </button>
                </div>
                <pre
                  className="max-h-[180px] overflow-auto rounded-[9px] p-3 font-mono-code text-[11.5px] leading-[1.5]"
                  style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
                >
                  {snippets.jsonConfig}
                </pre>
              </div>
            </>
          )}

          {tab === 'codex' && (
            <div>
              <div className="mb-1.5 flex items-center justify-between text-[11.5px]" style={{ color: 'var(--text-2)' }}>
                <span>
                  粘贴至 <code className="font-mono-code">~/.codex/config.toml</code>（TOML 格式）
                </span>
                <button
                  type="button"
                  data-testid="mcp-copy-codex-btn"
                  onClick={() => void handleCopy('codex', snippets.codexToml)}
                  className="inline-flex items-center gap-1 rounded-[6px] px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                  style={{
                    background: 'var(--accent-soft)',
                    color: 'var(--accent)',
                    border: '1px solid var(--accent-border)',
                  }}
                >
                  {copiedKey === 'codex' ? <Check size={12} /> : <Copy size={12} />}
                  {copiedKey === 'codex' ? '已复制' : '复制 TOML'}
                </button>
              </div>
              <pre
                data-testid="mcp-snippet-codex"
                className="overflow-auto rounded-[9px] p-3 font-mono-code text-[11.5px] leading-[1.5]"
                style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
              >
                {snippets.codexToml}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
