from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central config. All values overridable via environment variables or a .env file.
    Defaults are safe for local dev (SQLite, offline _EchoLLM)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database: Supabase PostgreSQL DSN in production, SQLite for local dev/tests.
    database_url: str = "sqlite:///./dev.db"

    # API security mode for admin write operations (POST /ingest).
    # - none: no app-level auth (public demo)
    # - api_key: require X-API-KEY header
    auth_mode: str = "none"
    ingest_api_key: str | None = None

    # CORS: local dev default is the Vite frontend port.
    allowed_origins: str = "http://localhost:5173"

    @property
    def allowed_origins_list(self) -> list[str]:
        if not self.allowed_origins:
            return []
        if self.allowed_origins.startswith("["):
            import json

            try:
                parsed = json.loads(self.allowed_origins)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            except json.JSONDecodeError:
                pass
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]

    # Gemini LLM (lightweight REST integration via GEMINI_API_KEY).
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"

    default_price_weight: float = 0.35
    default_lead_time_weight: float = 0.25
    default_quality_weight: float = 0.25
    default_sustainability_weight: float = 0.15

    log_level: str = "INFO"
    log_format: str = "%(asctime)s %(levelname)s %(name)s %(message)s"

    sentry_dsn: str | None = None
    environment: str = "development"

    @property
    def gemini_enabled(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def retriever_mode(self) -> str:
        return "postgres_hybrid" if self.database_url.startswith(("postgres://", "postgresql://")) else "sqlite_fts_keyword"


settings = Settings()
