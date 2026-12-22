"""Application settings loaded from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="",
        extra="ignore",
    )

    # ── Telegram ──────────────────────────────────────────────────────────
    CHICKADEE_TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_WEBHOOK_SECRET: str = ""
    CHICKADEE_ALLOWED_CHAT_IDS: str = "*"

    # ── FreeLLM (single OpenAI-compatible gateway, handles pooling) ───
    FREELLM_BASE_URL: str = "http://192.168.1.42:3001/v1"
    FREELLM_API_KEY: str = ""
    FREELLM_MODEL: str = "auto"
    # Comma-separated fallback models, tried in order after FREELLM_MODEL.
    FREELLM_FALLBACK_MODELS: str = ""

    # ── Transcription (YouTube audio → text via OpenRouter) ─────────────
    OPENROUTER_API_KEY: str = ""
    TRANSCRIPTION_MODEL: str = "xiaomi/mimo-v2.5"
    TRANSCRIPTION_FALLBACK_MODEL: str = "xiaomi/mimo-v2.6-flash"

    # ── Vault ────────────────────────────────────────────────────────────
    # VAULT_PATH is the in-container path the renderer writes to. The compose
    # file bind-mounts ./vault to /app/vault, so leave this alone in Docker.
    # Override only for local dev (e.g. VAULT_PATH=/home/you/some/folder).
    VAULT_PATH: str = "/app/vault"


settings = Settings()
