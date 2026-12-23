from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from app.config import settings
from app.db.repository import AtlasRepository

LLM_SETTINGS_KEY = "llm_config"

PROVIDER_PRESETS: list[dict[str, str]] = [
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "chat_model": "deepseek-chat",
        "fast_model": "deepseek-chat",
    },
    {
        "id": "siliconflow",
        "label": "硅基流动 SiliconFlow",
        "base_url": "https://api.siliconflow.cn/v1",
        "chat_model": "Qwen/Qwen2.5-Coder-32B-Instruct",
        "fast_model": "Qwen/Qwen2.5-7B-Instruct",
    },
    {
        "id": "dashscope",
        "label": "通义千问 DashScope",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "chat_model": "qwen-plus",
        "fast_model": "qwen-turbo",
    },
    {
        "id": "openai",
        "label": "OpenAI 官方",
        "base_url": "https://api.openai.com/v1",
        "chat_model": "gpt-4o-mini",
        "fast_model": "gpt-4o-mini",
    },
    {
        "id": "openrouter",
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "chat_model": "anthropic/claude-3.5-sonnet",
        "fast_model": "google/gemini-2.0-flash-001",
    },
    {
        "id": "ollama",
        "label": "本地 Ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "chat_model": "qwen2.5-coder:7b",
        "fast_model": "qwen2.5-coder:7b",
    },
    {
        "id": "custom",
        "label": "自定义 OpenAI 兼容",
        "base_url": "",
        "chat_model": "",
        "fast_model": "",
    },
]


@dataclass(slots=True)
class RuntimeLlmConfig:
    provider_preset: str
    base_url: str | None
    api_key: str | None
    chat_model: str
    fast_model: str
    enabled: bool = True

    @property
    def is_configured(self) -> bool:
        if not self.enabled:
            return False
        # Local Ollama works even with placeholder key "ollama"
        if self.provider_preset == "ollama" and self.base_url and self.chat_model:
            return True
        return bool(self.api_key and self.chat_model)

    @property
    def effective_api_key(self) -> str | None:
        if not self.is_configured:
            return None
        if self.provider_preset == "ollama" and not self.api_key:
            return "ollama"
        return self.api_key


def mask_api_key(raw: str | None) -> str:
    if not raw:
        return ""
    s = raw.strip()
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}...{s[-4:]}"


class SettingsService:
    """
    Manages runtime LLM API configuration with SQLite persistence + env fallback.
    Never returns plaintext API keys to frontend clients.
    """

    def __init__(self, repo: AtlasRepository) -> None:
        self.repo = repo

    def get_runtime_llm_config(self) -> RuntimeLlmConfig:
        stored = self.repo.get_setting(LLM_SETTINGS_KEY)
        if stored:
            return RuntimeLlmConfig(
                provider_preset=str(stored.get("provider_preset") or "custom"),
                base_url=(str(stored.get("base_url") or "").strip() or None),
                api_key=(str(stored.get("api_key") or "").strip() or None),
                chat_model=str(stored.get("chat_model") or settings.llm_model).strip(),
                fast_model=str(stored.get("fast_model") or stored.get("chat_model") or settings.llm_model).strip(),
                enabled=bool(stored.get("enabled", True)),
            )

        env_key = settings.effective_llm_api_key
        env_url = settings.effective_llm_base_url
        return RuntimeLlmConfig(
            provider_preset="custom" if env_key else "deepseek",
            base_url=env_url,
            api_key=env_key,
            chat_model=settings.llm_model,
            fast_model=settings.llm_model,
            enabled=True,
        )

    def get_public_llm_settings(self) -> dict[str, Any]:
        cfg = self.get_runtime_llm_config()
        stored = self.repo.get_setting(LLM_SETTINGS_KEY)
        source = "ui_saved" if stored else ("env" if settings.effective_llm_api_key else "none")
        return {
            "configured": cfg.is_configured,
            "enabled": cfg.enabled,
            "source": source,
            "provider_preset": cfg.provider_preset,
            "base_url": cfg.base_url or "",
            "chat_model": cfg.chat_model,
            "fast_model": cfg.fast_model,
            "has_api_key": bool(cfg.api_key),
            "api_key_masked": mask_api_key(cfg.api_key),
            "cache_entries": self.repo.count_ai_cache(),
            "presets": PROVIDER_PRESETS,
        }

    def update_llm_settings(
        self,
        *,
        provider_preset: str,
        base_url: str,
        chat_model: str,
        fast_model: str | None = None,
        api_key: str | None = None,
        clear_api_key: bool = False,
        enabled: bool = True,
    ) -> dict[str, Any]:
        current = self.get_runtime_llm_config()
        final_key: str | None
        if clear_api_key:
            final_key = None
        elif api_key is not None and api_key.strip() != "":
            final_key = api_key.strip()
        else:
            # Keep existing stored key when user only updates model or base_url
            final_key = current.api_key

        clean_chat = chat_model.strip() or current.chat_model or "gpt-4o-mini"
        clean_fast = (fast_model or "").strip() or clean_chat
        payload = {
            "provider_preset": (provider_preset or "custom").strip(),
            "base_url": base_url.strip(),
            "api_key": final_key or "",
            "chat_model": clean_chat,
            "fast_model": clean_fast,
            "enabled": bool(enabled),
        }
        self.repo.set_setting(LLM_SETTINGS_KEY, payload)
        return self.get_public_llm_settings()

    def test_llm_connection(
        self,
        *,
        provider_preset: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        chat_model: str | None = None,
    ) -> dict[str, Any]:
        current = self.get_runtime_llm_config()
        eff_preset = (provider_preset or current.provider_preset or "custom").strip()
        eff_url = (base_url if base_url is not None else (current.base_url or "")).strip() or None
        eff_key = (api_key.strip() if api_key and api_key.strip() else current.api_key)
        if eff_preset == "ollama" and not eff_key:
            eff_key = "ollama"
        eff_model = (chat_model or current.chat_model or "").strip()

        if not eff_key:
            return {
                "ok": False,
                "latency_ms": 0,
                "model": eff_model,
                "error": "未填写 API Key（若使用本地 Ollama 请选择 Ollama 预设）",
            }
        if not eff_model:
            return {
                "ok": False,
                "latency_ms": 0,
                "model": "",
                "error": "请填写有效的模型名称（如 deepseek-chat / qwen-plus / gpt-4o-mini）",
            }

        t0 = time.perf_counter()
        try:
            from openai import OpenAI

            client = OpenAI(
                api_key=eff_key,
                base_url=eff_url,
                timeout=15.0,
            )
            resp = client.chat.completions.create(
                model=eff_model,
                messages=[{"role": "user", "content": "Reply with OK"}],
                max_tokens=4,
                temperature=0.0,
            )
            latency = int((time.perf_counter() - t0) * 1000)
            reply = (resp.choices[0].message.content or "").strip() if resp.choices else "OK"
            return {
                "ok": True,
                "latency_ms": latency,
                "model": eff_model,
                "reply": reply[:40],
                "error": None,
            }
        except Exception as exc:
            latency = int((time.perf_counter() - t0) * 1000)
            msg = str(exc)
            if eff_key and len(eff_key) >= 4:
                msg = msg.replace(eff_key, "***")
            return {
                "ok": False,
                "latency_ms": latency,
                "model": eff_model,
                "error": f"{type(exc).__name__}: {msg[:220]}",
            }
