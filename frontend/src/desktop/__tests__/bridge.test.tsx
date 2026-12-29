import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { atlasApi } from '../../api/client';
import { CodeViewer } from '../../components/CodeViewer';
import { McpConfigModal, buildMcpSnippets } from '../../components/McpConfigModal';
import { RepoImportView } from '../../components/RepoImportView';
import {
  getApiBase,
  getAuthToken,
  initDesktopRuntime,
  isTauriDesktop,
  resetDesktopRuntimeForTest,
  saveHtmlReportNative,
} from '../bridge';

const mockInvoke = vi.fn();
const mockListen = vi.fn();
const mockOnDragDropEvent = vi.fn();

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (...args: unknown[]) => mockInvoke(...args),
}));

vi.mock('@tauri-apps/api/event', () => ({
  listen: (...args: unknown[]) => mockListen(...args),
}));

vi.mock('@tauri-apps/api/webview', () => ({
  getCurrentWebview: () => ({
    onDragDropEvent: (...args: unknown[]) => mockOnDragDropEvent(...args),
  }),
}));

function enableMockTauri() {
  (window as unknown as { __TAURI_INTERNALS__: Record<string, unknown> }).__TAURI_INTERNALS__ = {};
}

function disableMockTauri() {
  delete (window as unknown as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__;
}

function makeSseResponse(event: string, data: Record<string, unknown>): Response {
  const payload = `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(payload));
        controller.close();
      },
    }),
    { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
  );
}

describe('CodeAtlas Desktop bridge & native UX', () => {
  const fetchSpy = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    resetDesktopRuntimeForTest();
    disableMockTauri();
    vi.stubGlobal('fetch', fetchSpy);
    mockListen.mockResolvedValue(() => {});
    mockOnDragDropEvent.mockResolvedValue(() => {});
  });

  afterEach(() => {
    resetDesktopRuntimeForTest();
    disableMockTauri();
    vi.unstubAllGlobals();
  });

  it('short-circuits cleanly in standard Web mode', async () => {
    expect(isTauriDesktop()).toBe(false);
    expect(await initDesktopRuntime()).toBeNull();
    expect(getApiBase()).toBe('');
    expect(getAuthToken()).toBe('');
    expect(mockInvoke).not.toHaveBeenCalled();
  });

  it('boots desktop runtime and hot-updates api_base/auth_token on engine-state-changed', async () => {
    enableMockTauri();
    let engineEventHandler: ((ev: { payload: unknown }) => void) | undefined;
    mockListen.mockImplementation(async (_name: string, cb: (ev: { payload: unknown }) => void) => {
      engineEventHandler = cb;
      return () => {};
    });
    mockInvoke.mockResolvedValueOnce({
      api_base: 'http://127.0.0.1:45123',
      auth_token: 'tok-initial',
      engine_exe_path: 'C:\\Program Files\\CodeAtlas\\engine\\codeatlas-engine.exe',
      db_path: 'C:\\Users\\Demo\\AppData\\Roaming\\CodeAtlas\\codeatlas.db',
    });

    const info = await initDesktopRuntime();
    expect(info?.api_base).toBe('http://127.0.0.1:45123');
    expect(getApiBase()).toBe('http://127.0.0.1:45123');
    expect(getAuthToken()).toBe('tok-initial');

    const toasts: string[] = [];
    const onToast = (e: Event) => {
      toasts.push((e as CustomEvent<{ message: string }>).detail.message);
    };
    window.addEventListener('codeatlas:toast', onToast);

    engineEventHandler?.({
      payload: {
        status: 'ready',
        info: {
          api_base: 'http://127.0.0.1:49876',
          auth_token: 'tok-restarted',
          engine_exe_path: 'C:\\CodeAtlas\\codeatlas-engine.exe',
          db_path: 'C:\\Data\\codeatlas.db',
        },
      },
    });
    expect(getApiBase()).toBe('http://127.0.0.1:49876');
    expect(getAuthToken()).toBe('tok-restarted');
    expect(toasts.some((m) => m.includes('重新连接'))).toBe(true);

    engineEventHandler?.({
      payload: {
        status: 'failed',
        reason: 'crashed',
        log_path: 'C:\\logs\\engine.log',
      },
    });
    expect(getAuthToken()).toBe('');
    window.removeEventListener('codeatlas:toast', onToast);
  });

  it('injects dynamic api_base and X-CodeAtlas-Token across requestJson, streamExplain, and streamAsk', async () => {
    enableMockTauri();
    mockInvoke.mockResolvedValueOnce({
      api_base: 'http://127.0.0.1:47777',
      auth_token: 'secret-token-xyz',
      engine_exe_path: 'C:\\engine\\codeatlas-engine.exe',
      db_path: 'C:\\data\\codeatlas.db',
    });
    await initDesktopRuntime();

    fetchSpy.mockResolvedValueOnce(
      new Response(JSON.stringify({ repos: [], total: 0 }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    );
    await atlasApi.listRepos();
    expect(fetchSpy).toHaveBeenLastCalledWith(
      'http://127.0.0.1:47777/api/repos',
      expect.objectContaining({
        headers: expect.objectContaining({
          'Content-Type': 'application/json',
          'X-CodeAtlas-Token': 'secret-token-xyz',
        }),
      }),
    );

    fetchSpy.mockResolvedValueOnce(makeSseResponse('done', { cached: false, source: 'static_fallback' }));
    await atlasApi.streamExplain('r1', 'n1', {}, {});
    expect(fetchSpy).toHaveBeenLastCalledWith(
      'http://127.0.0.1:47777/api/repos/r1/explain',
      expect.objectContaining({
        headers: expect.objectContaining({ 'X-CodeAtlas-Token': 'secret-token-xyz' }),
      }),
    );

    fetchSpy.mockResolvedValueOnce(makeSseResponse('done', { source: 'static_fallback', node_count: 0 }));
    await atlasApi.streamAsk('r1', 'hello', 'engineer', {});
    expect(fetchSpy).toHaveBeenLastCalledWith(
      'http://127.0.0.1:47777/api/repos/r1/ask',
      expect.objectContaining({
        headers: expect.objectContaining({ 'X-CodeAtlas-Token': 'secret-token-xyz' }),
      }),
    );
  });

  it('handles all 7 drag-drop states and native folder picker in RepoImportView', async () => {
    enableMockTauri();
    let dragHandler: ((ev: { payload: { type: string; paths?: string[] } }) => void) | undefined;
    mockOnDragDropEvent.mockImplementation(async (cb: typeof dragHandler) => {
      dragHandler = cb;
      return () => {};
    });

    const toasts: string[] = [];
    const onToast = (e: Event) => {
      toasts.push((e as CustomEvent<{ message: string }>).detail.message);
    };
    window.addEventListener('codeatlas:toast', onToast);

    render(
      <RepoImportView
        repos={[]}
        indexingStatus={null}
        indexingError={null}
        onStartIndex={vi.fn()}
        onOpenRepo={vi.fn()}
        onDeleteRepo={vi.fn()}
      />,
    );

    // Native browse folder button visible in desktop mode
    mockInvoke.mockResolvedValueOnce('D:\\work\\my-repo');
    fireEvent.click(screen.getByTestId('browse-folder-btn'));
    const input = screen.getByTestId('repo-path-input') as HTMLInputElement;
    await waitFor(() => expect(input.value).toBe('D:\\work\\my-repo'));

    await waitFor(() => expect(dragHandler).toBeDefined());

    // 1. enter / over shows overlay
    dragHandler!({ payload: { type: 'enter', paths: ['D:\\a'] } });
    await waitFor(() => expect(screen.getByTestId('repo-drop-overlay')).toBeInTheDocument());

    // 2. leave hides overlay
    dragHandler!({ payload: { type: 'leave' } });
    await waitFor(() => expect(screen.queryByTestId('repo-drop-overlay')).not.toBeInTheDocument());

    // 3. empty drop ignored
    dragHandler!({ payload: { type: 'drop', paths: [] } });
    expect(mockInvoke).toHaveBeenCalledTimes(1);

    // 4. single directory fills input + toast
    mockInvoke.mockResolvedValueOnce([
      { path: 'D:\\repos\\alpha', exists: true, is_dir: true, name: 'alpha' },
    ]);
    dragHandler!({ payload: { type: 'drop', paths: ['D:\\repos\\alpha'] } });
    await waitFor(() => expect(input.value).toBe('D:\\repos\\alpha'));
    expect(toasts.some((m) => m.includes('alpha'))).toBe(true);

    // 5. single file rejected, keeps previous input
    mockInvoke.mockResolvedValueOnce([
      { path: 'D:\\repos\\README.md', exists: true, is_dir: false, name: 'README.md' },
    ]);
    dragHandler!({ payload: { type: 'drop', paths: ['D:\\repos\\README.md'] } });
    await waitFor(() => expect(screen.getByTestId('repo-drop-error')).toHaveTextContent('README.md'));
    expect(input.value).toBe('D:\\repos\\alpha');

    // 6. multi items with directory picks first dir + toast
    mockInvoke.mockResolvedValueOnce([
      { path: 'D:\\repos\\f.txt', exists: true, is_dir: false, name: 'f.txt' },
      { path: 'D:\\repos\\beta', exists: true, is_dir: true, name: 'beta' },
    ]);
    dragHandler!({ payload: { type: 'drop', paths: ['D:\\repos\\f.txt', 'D:\\repos\\beta'] } });
    await waitFor(() => expect(input.value).toBe('D:\\repos\\beta'));
    expect(toasts.some((m) => m.includes('其余 1 项已忽略'))).toBe(true);

    // 7. multi items all invalid/files shows error
    mockInvoke.mockResolvedValueOnce([
      { path: 'D:\\a.txt', exists: true, is_dir: false, name: 'a.txt' },
      { path: 'D:\\missing', exists: false, is_dir: false, name: 'missing' },
    ]);
    dragHandler!({ payload: { type: 'drop', paths: ['D:\\a.txt', 'D:\\missing'] } });
    await waitFor(() => expect(screen.getByTestId('repo-drop-error')).toHaveTextContent('不包含有效文件夹'));

    window.removeEventListener('codeatlas:toast', onToast);
  });

  it('intercepts IDE deep links in CodeViewer and emits error toast on failure', async () => {
    enableMockTauri();
    mockInvoke.mockRejectedValueOnce(new Error('未找到 Cursor'));
    const toasts: string[] = [];
    const onToast = (e: Event) => {
      toasts.push((e as CustomEvent<{ message: string }>).detail.message);
    };
    window.addEventListener('codeatlas:toast', onToast);

    render(
      <CodeViewer
        source={{
          path: 'src/main.py',
          language: 'python',
          total_lines: 1,
          window: [1, 1],
          highlight: [1, 1],
          has_comments: true,
          content: 'print("hi")',
          content_sha256: 'abc123',
          file_node: null,
          symbols: [],
          lines: [{ line: 1, text: 'print("hi")' }],
          call_links: [],
        }}
        loading={false}
        error={null}
        repoRootPath="D:/demo"
        annotationsEnabled={false}
        annotationsLoading={false}
        annotationData={null}
        onToggleAnnotations={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId('open-in-cursor-link'));
    await waitFor(() => expect(mockInvoke).toHaveBeenCalledWith('open_external_uri', { uri: 'cursor://file/D:/demo/src/main.py:1' }));
    await waitFor(() => expect(toasts.some((m) => m.includes('未找到 Cursor'))).toBe(true));

    window.removeEventListener('codeatlas:toast', onToast);
  });

  it('saves HTML report via native command and supports silent cancel', async () => {
    enableMockTauri();
    mockInvoke.mockResolvedValueOnce('D:\\exports\\report.html');
    expect(await saveHtmlReportNative('report.html', '<html></html>')).toBe('D:\\exports\\report.html');
    expect(mockInvoke).toHaveBeenLastCalledWith('save_export_file', {
      default_name: 'report.html',
      content: '<html></html>',
    });

    mockInvoke.mockResolvedValueOnce(null);
    expect(await saveHtmlReportNative('report.html', '<html></html>')).toBeNull();
  });

  it('properly escapes Windows backslashes in Cursor JSON, Claude CLI, and Codex TOML snippets', () => {
    const exe = 'C:\\Users\\Demo\\AppData\\Local\\CodeAtlas\\engine\\codeatlas-engine.exe';
    const db = 'C:\\Users\\Demo\\AppData\\Roaming\\CodeAtlas\\codeatlas.db';
    const { jsonConfig, claudeCli, codexToml } = buildMcpSnippets(exe, db);

    const parsed = JSON.parse(jsonConfig);
    expect(parsed.mcpServers.codeatlas.command).toBe(exe);
    expect(parsed.mcpServers.codeatlas.args).toEqual(['mcp', '--db-path', db]);
    expect(claudeCli).toContain('claude mcp add codeatlas -- ');
    expect(claudeCli).toContain(JSON.stringify(exe));
    expect(codexToml).toContain('[mcp_servers.codeatlas]');
    expect(codexToml).toContain(`command = ${JSON.stringify(exe)}`);

    render(<McpConfigModal open onClose={vi.fn()} />);
    expect(screen.getByTestId('mcp-snippet-cursor')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('mcp-tab-codex'));
    expect(screen.getByTestId('mcp-snippet-codex')).toHaveTextContent('[mcp_servers.codeatlas]');
  });
});
