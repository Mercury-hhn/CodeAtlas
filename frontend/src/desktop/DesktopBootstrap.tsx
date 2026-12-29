import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { AlertTriangle, Check, Copy, Loader2, RefreshCw } from 'lucide-react';
import {
  type EngineBootError,
  initDesktopRuntime,
  isTauriDesktop,
  restartDesktopEngine,
  subscribeEngineState,
} from './bridge';

interface DesktopBootstrapProps {
  children: ReactNode;
}

function normalizeBootError(err: unknown): EngineBootError {
  if (err && typeof err === 'object') {
    const rec = err as Partial<EngineBootError>;
    if (typeof rec.reason === 'string') {
      return {
        reason: rec.reason,
        log_path: rec.log_path || '%APPDATA%\\CodeAtlas\\logs\\engine.log',
        tail: rec.tail || '',
      };
    }
  }
  return {
    reason: err instanceof Error ? err.message : String(err),
    log_path: '%APPDATA%\\CodeAtlas\\logs\\engine.log',
    tail: '',
  };
}

async function copyText(text: string): Promise<boolean> {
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

export function DesktopBootstrap({ children }: DesktopBootstrapProps) {
  const desktop = isTauriDesktop();
  const [phase, setPhase] = useState<'booting' | 'ready' | 'error'>(desktop ? 'booting' : 'ready');
  const [slowHint, setSlowHint] = useState(false);
  const [error, setError] = useState<EngineBootError | null>(null);
  const [restarting, setRestarting] = useState(false);
  const [copied, setCopied] = useState(false);

  const boot = useCallback(async () => {
    setPhase('booting');
    setError(null);
    setSlowHint(false);
    try {
      await initDesktopRuntime();
      setPhase('ready');
    } catch (err) {
      setError(normalizeBootError(err));
      setPhase('error');
    }
  }, []);

  useEffect(() => {
    if (!desktop) return;
    let active = true;
    const timer = window.setTimeout(() => {
      if (active) setSlowHint(true);
    }, 3000);

    const unsubscribe = subscribeEngineState((ev) => {
      if (!active) return;
      if (ev.status === 'ready') {
        setError(null);
        setPhase('ready');
      } else {
        setError({
          reason: ev.reason,
          log_path: ev.log_path,
          tail: ev.tail || '',
        });
        setPhase('error');
      }
    });

    void boot();

    return () => {
      active = false;
      window.clearTimeout(timer);
      unsubscribe();
    };
  }, [desktop, boot]);

  if (!desktop || phase === 'ready') {
    return <>{children}</>;
  }

  if (phase === 'booting') {
    return (
      <div
        data-testid="desktop-boot-screen"
        className="flex h-screen w-screen flex-col items-center justify-center px-6 text-center"
        style={{ background: 'var(--bg)', color: 'var(--text-1)' }}
      >
        <Loader2 size={28} className="animate-spin" style={{ color: 'var(--accent)' }} />
        <div className="mt-4 text-[16px] font-semibold tracking-[-0.01em]">
          正在启动 CodeAtlas 本地引擎
        </div>
        {slowHint && (
          <div className="mt-2 text-[12.5px]" style={{ color: 'var(--text-2)' }}>
            首次启动正在加载本地解析引擎，请稍候…
          </div>
        )}
      </div>
    );
  }

  const handleRestart = async () => {
    if (restarting) return;
    setRestarting(true);
    try {
      await restartDesktopEngine();
      setError(null);
      setPhase('ready');
    } catch (err) {
      setError(normalizeBootError(err));
      setPhase('error');
    } finally {
      setRestarting(false);
    }
  };

  const handleCopyDiagnostic = async () => {
    const diag = [
      'CodeAtlas Desktop Engine Error',
      `Reason: ${error?.reason || 'unknown'}`,
      `Log: ${error?.log_path || ''}`,
      '',
      error?.tail || '(no log tail)',
    ].join('\n');
    const ok = await copyText(diag);
    if (ok) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <div
      data-testid="desktop-error-screen"
      className="flex h-screen w-screen items-center justify-center px-6"
      style={{ background: 'var(--bg)', color: 'var(--text-1)' }}
    >
      <div
        className="w-full max-w-[560px] rounded-[14px] p-6"
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--danger-border)',
          boxShadow: 'var(--shadow-md)',
        }}
      >
        <div className="flex items-start gap-3">
          <div
            className="grid h-9 w-9 shrink-0 place-items-center rounded-[9px]"
            style={{ background: 'var(--danger-soft)', color: 'var(--danger)' }}
          >
            <AlertTriangle size={18} />
          </div>
          <div className="min-w-0 flex-1">
            <h1 className="text-[15px] font-semibold">本地解析引擎启动失败</h1>
            <p className="mt-1 text-[12.5px]" style={{ color: 'var(--danger)' }}>
              {error?.reason}
            </p>
            <div className="mt-2 font-mono-code text-[11px] break-all" style={{ color: 'var(--text-3)' }}>
              日志文件：{error?.log_path}
            </div>
          </div>
        </div>

        {error?.tail && (
          <details className="mt-4">
            <summary
              className="cursor-pointer text-[12px] font-medium"
              style={{ color: 'var(--text-2)' }}
            >
              查看最近日志输出
            </summary>
            <pre
              className="mt-2 max-h-[200px] overflow-auto rounded-[8px] p-3 font-mono-code text-[11px] leading-[1.45] whitespace-pre-wrap"
              style={{
                background: 'var(--code-bg)',
                border: '1px solid var(--border)',
                color: 'var(--text-2)',
              }}
            >
              {error.tail}
            </pre>
          </details>
        )}

        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={() => void handleCopyDiagnostic()}
            className="inline-flex h-9 items-center gap-1.5 rounded-[8px] px-3 text-[12.5px] font-medium cursor-pointer"
            style={{
              background: 'var(--surface-subtle)',
              border: '1px solid var(--border)',
              color: 'var(--text-2)',
            }}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />}
            {copied ? '已复制诊断信息' : '复制诊断信息'}
          </button>
          <button
            type="button"
            data-testid="desktop-restart-engine-btn"
            disabled={restarting}
            onClick={() => void handleRestart()}
            className="inline-flex h-9 items-center gap-1.5 rounded-[8px] px-4 text-[12.5px] font-semibold cursor-pointer disabled:opacity-50"
            style={{
              background: 'var(--text-1)',
              color: 'var(--surface)',
            }}
          >
            {restarting ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            重新启动引擎
          </button>
        </div>
      </div>
    </div>
  );
}
