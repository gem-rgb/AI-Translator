"""Configuration management for the local conversation translator."""

import json
import os
from typing import Any, Optional

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".translator")
CONFIG_FILE = os.path.join(CONFIG_DIR, "settings.json")

DEFAULTS: dict[str, Any] = {
    # Translation settings
    "target_language": "en",             # translate TO this language
    "translation_mode": "online",        # "online" or "offline"
    "translation_provider": "google",    # "google", "mymemory", "pons", "linguee"
    "translation_router": "smart",       # "smart" or "manual"
    "translation_style": "neutral",      # "neutral", "formal", "casual", "academic"
    "translation_domain": "general",     # "general", "legal", "medical", "business"
    "translation_multi_provider": False,
    "translation_quality_gate": False,
    "conversation_memory_size": 12,
    "cache_size": 256,                   # max cached translations
    "openai_api_key": "",
    "openai_translation_model": "gpt-4.1-mini",
    "deepl_api_key": "",
    "billing_plan": "starter",
    "billing_cycle": "monthly",
    "billing_currency": "USD",
    "billing_rate_per_million_chars": 12.0,
    "billing_character_quota": 1000000,
    "billing_api_key_name": "Primary API key",
    "billing_api_key": "",
    "rate_limit_per_minute": 120,
    "rate_limit_per_day": 50000,
    "speech_stt_provider": "whisper",    # "whisper", "openai-whisper", "vosk"
    "speech_tts_provider": "coqui",      # "coqui", "google"
    "whisper_model": "base",
    "openai_whisper_model": "whisper-1",
    "coqui_tts_model": "tts_models/en/ljspeech/tacotron2-DDC",
    "coqui_tts_gpu": False,
    "vosk_model_path": "",
    "telegram_auto_voice_reply": False,
    "metrics_enabled": True,

    # Conversation source settings
    "telegram_api_id": "",
    "telegram_api_hash": "",
    "telegram_session_name": "telegram_translator",
    "telegram_phone": "",
    "telegram_selected_channel": "",
    "selected_source_id": "",
    "telegram_page_size": 30,
    "server_host": "127.0.0.1",
    "server_port": 8000,
}

class Config:
    """Manage application settings with JSON persistence."""

    def __init__(self) -> None:
        self._settings: dict[str, Any] = dict(DEFAULTS)
        self._load()

    def _load(self) -> None:
        """Load settings from disk, merging with defaults."""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if not isinstance(saved, dict):
                    return
                filtered: dict[str, Any] = {k: saved[k] for k in DEFAULTS if k in saved}
                legacy_selected = saved.get("telegram_selected_channel", "")
                if not filtered.get("selected_source_id") and isinstance(legacy_selected, str):
                    filtered["selected_source_id"] = legacy_selected
                if not filtered.get("telegram_selected_channel") and filtered.get("selected_source_id"):
                    filtered["telegram_selected_channel"] = filtered["selected_source_id"]
                self._settings.update(filtered)
                if filtered != saved:
                    self.save()
            except (json.JSONDecodeError, IOError):
                pass  # use defaults on corrupt file

    def save(self) -> None:
        """Persist current settings to disk."""
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(self._settings, f, indent=2)

    def get(self, key: str, default: Optional[Any] = None) -> Any:
        return self._settings.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._settings[key] = value
        self.save()

    def reset(self) -> None:
        """Reset all settings to defaults."""
        self._settings = dict(DEFAULTS)
        self.save()

    def __getitem__(self, key: str) -> Any:
        return self._settings[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.set(key, value)

    def __repr__(self) -> str:
        return f"Config({json.dumps(self._settings, indent=2)})"


# Singleton instance
config = Config()
