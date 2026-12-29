import type { UnlistenFn } from '@tauri-apps/api/event';

export interface DesktopRuntimeInfo {
  api_base: string;
  auth_token: string;
  engine_exe_path: string;
  db_path: string;
}

export interface EngineBootError {
  reason: string;
  log_path: string;
  tail: string;
}

export interface DroppedPathInfo {
  path: string;
  exists: boolean;
  is_dir: boolean;
  name: string;
}

export type EngineStateEvent =
  | { status: 'ready'; info: DesktopRuntimeInfo }
  | { status: 'failed'; reason: string; log_path: string; tail?: string };

export interface DesktopToastPayload {
  message: string;
  type?: 'info' | 'success' | 'error';
}

export type DesktopDragDropEvent =
  | { type: 'enter'; paths: string[] }
  | { type: 'over' }
  | { type: 'drop'; paths: string[] }
  | { type: 'leave' };

let runtimeInfo: DesktopRuntimeInfo | null = null;
let engineEventUnlisten: UnlistenFn | null = null;
let initPromise: Promise<DesktopRuntimeInfo | null> | null = null;
const stateListeners = new Set<(event: EngineStateEvent) => void>();

export function isTauriDesktop(): boolean {
  if (typeof window === 'undefined') return false;
  const internals = (window as unknown as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__;
  return typeof internals === 'object' && internals !== null;
}

export function getDesktopRuntimeInfo(): DesktopRuntimeInfo | null {
  return runtimeInfo;
}

export function getApiBase(): string {
  if (runtimeInfo?.api_base) {
    return runtimeInfo.api_base.replace(/\/+$/, '');
  }
  const envBase = import.meta.env.VITE_API_BASE as string | undefined;
  return envBase ? envBase.replace(/\/+$/, '') : '';
}

export function getAuthToken(): string {
  return runtimeInfo?.auth_token || '';
}

export function emitDesktopToast(message: string, type: DesktopToastPayload['type'] = 'info'): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(
    new CustomEvent<DesktopToastPayload>('codeatlas:toast', {
      detail: { message, type },
    }),
  );
}

export function subscribeEngineState(listener: (event: EngineStateEvent) => void): () => void {
  stateListeners.add(listener);
  return () => {
    stateListeners.delete(listener);
  };
}

function notifyEngineState(event: EngineStateEvent): void {
  if (event.status === 'ready') {
    runtimeInfo = event.info;
    emitDesktopToast('后端引擎已重新连接', 'success');
  } else {
    runtimeInfo = null;
    emitDesktopToast('后端引擎已停止，请重新启动', 'error');
  }
  for (const listener of stateListeners) {
    listener(event);
  }
}

export async function initDesktopRuntime(): Promise<DesktopRuntimeInfo | null> {
  if (!isTauriDesktop()) return null;
  if (initPromise) return initPromise;

  initPromise = (async () => {
    try {
      const [{ invoke }, { listen }] = await Promise.all([
        import('@tauri-apps/api/core'),
        import('@tauri-apps/api/event'),
      ]);

      if (!engineEventUnlisten) {
        engineEventUnlisten = await listen<EngineStateEvent>('engine-state-changed', (ev) => {
          if (ev.payload) {
            notifyEngineState(ev.payload);
          }
        });
      }

      const info = await invoke<DesktopRuntimeInfo>('get_runtime_info');
      runtimeInfo = info;
      return info;
    } catch (err) {
      initPromise = null;
      throw err;
    }
  })();

  return initPromise;
}

export async function restartDesktopEngine(): Promise<DesktopRuntimeInfo> {
  const { invoke } = await import('@tauri-apps/api/core');
  const info = await invoke<DesktopRuntimeInfo>('restart_engine');
  runtimeInfo = info;
  return info;
}

export async function pickRepositoryFolder(title = '选择本地代码仓库目录'): Promise<string | null> {
  if (!isTauriDesktop()) return null;
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<string | null>('pick_directory', { title });
}

export async function inspectDroppedPaths(paths: string[]): Promise<DroppedPathInfo[]> {
  if (!isTauriDesktop() || !paths.length) return [];
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<DroppedPathInfo[]>('inspect_paths', { paths });
}

export async function saveHtmlReportNative(defaultName: string, content: string): Promise<string | null> {
  if (!isTauriDesktop()) return null;
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<string | null>('save_export_file', {
    default_name: defaultName,
    content,
  });
}

export async function openExternalUri(uri: string): Promise<void> {
  if (!isTauriDesktop()) return;
  const { invoke } = await import('@tauri-apps/api/core');
  await invoke<void>('open_external_uri', { uri });
}

export function subscribeFileDrop(handler: (event: DesktopDragDropEvent) => void): () => void {
  if (!isTauriDesktop()) return () => {};
  let cancelled = false;
  let unlisten: UnlistenFn | null = null;

  void import('@tauri-apps/api/webview')
    .then(async ({ getCurrentWebview }) => {
      const fn = await getCurrentWebview().onDragDropEvent((ev) => {
        if (cancelled) return;
        const payload = ev.payload as { type: string; paths?: string[] };
        if (payload.type === 'enter') {
          handler({ type: 'enter', paths: payload.paths || [] });
        } else if (payload.type === 'over') {
          handler({ type: 'over' });
        } else if (payload.type === 'drop') {
          handler({ type: 'drop', paths: payload.paths || [] });
        } else {
          handler({ type: 'leave' });
        }
      });
      if (cancelled) {
        fn();
      } else {
        unlisten = fn;
      }
    })
    .catch(() => {
      // Ignore drag-drop registration errors outside webview runtime.
    });

  return () => {
    cancelled = true;
    if (unlisten) {
      unlisten();
      unlisten = null;
    }
  };
}

export function resetDesktopRuntimeForTest(): void {
  runtimeInfo = null;
  initPromise = null;
  stateListeners.clear();
  if (engineEventUnlisten) {
    engineEventUnlisten();
    engineEventUnlisten = null;
  }
}
