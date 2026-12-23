import { useEffect, useState } from 'react';
import {
  CheckCircle2,
  KeyRound,
  Loader2,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
  XCircle,
  Zap,
} from 'lucide-react';
import { atlasApi } from '../api/client';
import type { LlmPreset, LlmSettingsPublic, LlmTestResult } from '../types/atlas';

interface LlmSettingsModalProps {
  open: boolean;
  onClose: () => void;
  onSaved: (updated: LlmSettingsPublic) => void;
}

export function LlmSettingsModal({ open, onClose, onSaved }: LlmSettingsModalProps) {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [presets, setPresets] = useState<LlmPreset[]>([]);
  const [providerPreset, setProviderPreset] = useState('deepseek');
  const [baseUrl, setBaseUrl] = useState('https://api.deepseek.com/v1');
  const [apiKey, setApiKey] = useState('');
  const [hasSavedKey, setHasSavedKey] = useState(false);
  const [maskedKey, setMaskedKey] = useState('');
  const [chatModel, setChatModel] = useState('deepseek-chat');
  const [fastModel, setFastModel] = useState('deepseek-chat');
  const [enabled, setEnabled] = useState(true);
  const [cacheEntries, setCacheEntries] = useState(0);
  const [testResult, setTestResult] = useState<LlmTestResult | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setTestResult(null);
    setFeedback(null);
    void atlasApi
      .getLlmSettings()
      .then((s) => {
        setPresets(s.presets || []);
        setProviderPreset(s.provider_preset || 'deepseek');
        setBaseUrl(s.base_url || '');
        setChatModel(s.chat_model || '');
        setFastModel(s.fast_model || s.chat_model || '');
        setHasSavedKey(s.has_api_key);
        setMaskedKey(s.api_key_masked || '');
        setApiKey('');
        setEnabled(s.enabled);
        setCacheEntries(s.cache_entries || 0);
      })
      .finally(() => setLoading(false));
  }, [open]);

  if (!open) return null;

  const applyPreset = (p: LlmPreset) => {
    setProviderPreset(p.id);
    if (p.base_url) setBaseUrl(p.base_url);
    if (p.chat_model) setChatModel(p.chat_model);
    if (p.fast_model) setFastModel(p.fast_model);
    setTestResult(null);
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await atlasApi.testLlmSettings({
        provider_preset: providerPreset,
        base_url: baseUrl,
        api_key: apiKey || undefined,
        chat_model: chatModel,
      });
      setTestResult(res);
    } catch (err) {
      setTestResult({
        ok: false,
        latency_ms: 0,
        model: chatModel,
        error: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async (clearKey = false) => {
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await atlasApi.updateLlmSettings({
        provider_preset: providerPreset,
        base_url: baseUrl,
        api_key: clearKey ? undefined : apiKey || undefined,
        clear_api_key: clearKey,
        chat_model: chatModel.trim() || 'gpt-4o-mini',
        fast_model: fastModel.trim() || chatModel.trim() || 'gpt-4o-mini',
        enabled,
      });
      setHasSavedKey(updated.has_api_key);
      setMaskedKey(updated.api_key_masked);
      setApiKey('');
      onSaved(updated);
      setFeedback(clearKey ? '已清除本地保存的 API Key，已切回离线静态模式' : '已保存并热生效（无需重启后端服务）');
    } catch (err) {
      setFeedback(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleClearCache = async () => {
    const res = await atlasApi.clearAiCache();
    setCacheEntries(0);
    setFeedback(`已清空 ${res.cleared} 条本地 AI 解读与虚拟注释缓存`);
  };

  return (
    <div
      data-testid="llm-settings-modal"
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: 'rgba(12, 13, 16, 0.48)', backdropFilter: 'blur(3px)' }}
      onClick={onClose}
    >
      <div
        className="w-full max-w-[580px] overflow-hidden rounded-[14px]"
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          boxShadow: 'var(--shadow-md)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div
          className="flex items-center justify-between px-5 py-3.5"
          style={{ borderBottom: '1px solid var(--border)' }}
        >
          <div className="flex items-center gap-2">
            <Sparkles size={15} style={{ color: 'var(--accent)' }} />
            <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>
              AI 模型配置中心（OpenAI 兼容 · 本地热生效）
            </span>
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

        {/* Body */}
        <div className="max-h-[75vh] overflow-y-auto px-5 py-4 space-y-4">
          {loading ? (
            <div className="flex items-center justify-center py-8 text-[12.5px]" style={{ color: 'var(--text-3)' }}>
              <Loader2 size={15} className="mr-2 animate-spin" />
              正在加载配置...
            </div>
          ) : (
            <>
              <div
                className="flex items-start gap-2 rounded-[9px] px-3 py-2.5 text-[12px]"
                style={{
                  background: 'var(--surface-subtle)',
                  border: '1px solid var(--border)',
                  color: 'var(--text-2)',
                }}
              >
                <ShieldCheck size={15} className="mt-0.5 shrink-0" style={{ color: 'var(--ok)' }} />
                <span>
                  配置仅保存在本机 SQLite 数据库中，API Key 全程脱敏不回传明文。未配置 Key 时所有静态图谱、影响面与 X-Ray 体检照常离线运行；配置后立即解锁
                  <strong style={{ color: 'var(--text-1)' }}>真大模型语义导览、问图谱与行内注释</strong>。
                </span>
              </div>

              {/* Provider Presets */}
              <div>
                <div className="mb-1.5 text-[12px] font-semibold" style={{ color: 'var(--text-1)' }}>
                  快捷厂商预设
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {presets.map((p) => {
                    const active = providerPreset === p.id;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        data-testid={`preset-${p.id}`}
                        onClick={() => applyPreset(p)}
                        className="rounded-[7px] px-2.5 py-1 text-[11.5px] font-medium transition-colors cursor-pointer"
                        style={{
                          background: active ? 'var(--accent-soft)' : 'var(--surface-subtle)',
                          color: active ? 'var(--accent)' : 'var(--text-2)',
                          border: `1px solid ${active ? 'var(--accent-border)' : 'var(--border)'}`,
                        }}
                      >
                        {p.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Base URL */}
              <div>
                <label className="mb-1 block text-[12px] font-medium" style={{ color: 'var(--text-2)' }}>
                  Base URL（OpenAI 兼容接口地址）
                </label>
                <input
                  data-testid="llm-base-url-input"
                  type="text"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="https://api.deepseek.com/v1"
                  className="h-9 w-full rounded-[8px] px-3 font-mono-code text-[12px] outline-none"
                  style={{
                    background: 'var(--surface-subtle)',
                    border: '1px solid var(--border-strong)',
                    color: 'var(--text-1)',
                  }}
                />
              </div>

              {/* API Key */}
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <label className="text-[12px] font-medium" style={{ color: 'var(--text-2)' }}>
                    API Key {hasSavedKey ? `（已保存：${maskedKey}，留空则沿用）` : '（本地 Ollama 可留空）'}
                  </label>
                  {hasSavedKey && (
                    <button
                      type="button"
                      onClick={() => void handleSave(true)}
                      className="text-[11px] cursor-pointer hover:underline"
                      style={{ color: 'var(--danger)' }}
                    >
                      清除已存 Key
                    </button>
                  )}
                </div>
                <div
                  className="flex h-9 items-center gap-2 rounded-[8px] px-3"
                  style={{
                    background: 'var(--surface-subtle)',
                    border: '1px solid var(--border-strong)',
                  }}
                >
                  <KeyRound size={13.5} style={{ color: 'var(--text-3)' }} />
                  <input
                    data-testid="llm-api-key-input"
                    type="password"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder={hasSavedKey ? '••••••••••••（如需更换请输入新 Key）' : 'sk-...'}
                    className="w-full border-none bg-transparent font-mono-code text-[12px] outline-none"
                    style={{ color: 'var(--text-1)' }}
                  />
                </div>
              </div>

              {/* Dual Model Routing */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-[12px] font-medium" style={{ color: 'var(--text-2)' }}>
                    主分析模型（问答 / 解读 / 导览）
                  </label>
                  <input
                    data-testid="llm-chat-model-input"
                    type="text"
                    value={chatModel}
                    onChange={(e) => setChatModel(e.target.value)}
                    placeholder="deepseek-chat"
                    className="h-9 w-full rounded-[8px] px-3 font-mono-code text-[12px] outline-none"
                    style={{
                      background: 'var(--surface-subtle)',
                      border: '1px solid var(--border-strong)',
                      color: 'var(--text-1)',
                    }}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[12px] font-medium" style={{ color: 'var(--text-2)' }}>
                    轻量快模型（行内虚拟注释，可与主模型相同）
                  </label>
                  <input
                    data-testid="llm-fast-model-input"
                    type="text"
                    value={fastModel}
                    onChange={(e) => setFastModel(e.target.value)}
                    placeholder="deepseek-chat"
                    className="h-9 w-full rounded-[8px] px-3 font-mono-code text-[12px] outline-none"
                    style={{
                      background: 'var(--surface-subtle)',
                      border: '1px solid var(--border-strong)',
                      color: 'var(--text-1)',
                    }}
                  />
                </div>
              </div>

              {/* Enable toggle + cache stats */}
              <div className="flex items-center justify-between pt-1">
                <label className="inline-flex items-center gap-2 text-[12px] cursor-pointer" style={{ color: 'var(--text-2)' }}>
                  <input
                    type="checkbox"
                    checked={enabled}
                    onChange={(e) => setEnabled(e.target.checked)}
                  />
                  启用在线 LLM 语义增强（取消勾选可随时切回零消耗纯静态模式）
                </label>

                <button
                  type="button"
                  onClick={() => void handleClearCache()}
                  className="inline-flex items-center gap-1 rounded-[6px] px-2 py-1 text-[11px] cursor-pointer"
                  style={{
                    background: 'var(--surface-subtle)',
                    border: '1px solid var(--border)',
                    color: 'var(--text-2)',
                  }}
                >
                  <Trash2 size={11} />
                  清空缓存 ({cacheEntries})
                </button>
              </div>

              {/* Test Result Banner */}
              {testResult && (
                <div
                  className="flex items-start gap-2 rounded-[9px] px-3 py-2 text-[12px]"
                  style={{
                    background: testResult.ok ? 'var(--ok-soft)' : 'var(--danger-soft)',
                    border: `1px solid ${testResult.ok ? 'var(--ok-border)' : 'var(--danger-border)'}`,
                    color: testResult.ok ? 'var(--ok)' : 'var(--danger)',
                  }}
                >
                  {testResult.ok ? (
                    <CheckCircle2 size={15} className="mt-0.5 shrink-0" />
                  ) : (
                    <XCircle size={15} className="mt-0.5 shrink-0" />
                  )}
                  <div className="min-w-0">
                    {testResult.ok
                      ? `连通成功！模型 ${testResult.model} 响应延迟 ${testResult.latency_ms}ms`
                      : `连通失败：${testResult.error}`}
                  </div>
                </div>
              )}

              {feedback && (
                <div
                  className="rounded-[8px] px-3 py-2 text-[12px]"
                  style={{
                    background: 'var(--accent-soft)',
                    border: '1px solid var(--accent-border)',
                    color: 'var(--accent)',
                  }}
                >
                  {feedback}
                </div>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        <div
          className="flex items-center justify-between px-5 py-3"
          style={{ borderTop: '1px solid var(--border)', background: 'var(--surface-subtle)' }}
        >
          <button
            type="button"
            data-testid="llm-test-btn"
            disabled={testing || loading}
            onClick={() => void handleTest()}
            className="inline-flex h-8 items-center gap-1.5 rounded-[8px] px-3 text-[12px] font-medium cursor-pointer disabled:opacity-50"
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--border-strong)',
              color: 'var(--text-1)',
            }}
          >
            {testing ? <Loader2 size={13} className="animate-spin" /> : <Zap size={13} />}
            测试连通性
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="h-8 rounded-[8px] px-3 text-[12px] font-medium cursor-pointer"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--border)',
                color: 'var(--text-2)',
              }}
            >
              关闭
            </button>
            <button
              type="button"
              data-testid="llm-save-btn"
              disabled={saving || loading}
              onClick={() => void handleSave(false)}
              className="inline-flex h-8 items-center gap-1.5 rounded-[8px] px-4 text-[12px] font-semibold cursor-pointer disabled:opacity-50"
              style={{
                background: 'var(--text-1)',
                color: 'var(--surface)',
              }}
            >
              {saving && <Loader2 size={12.5} className="animate-spin" />}
              保存并热生效
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
