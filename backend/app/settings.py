from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTFLIGHT_", extra="ignore")
    database_url: str = "postgresql+psycopg://agentflight:agentflight@localhost:5432/agentflight"
    demo_mode: bool = True
    bootstrap_token: str | None = None
    live_inference_enabled: bool = False
    live_admin_token: str | None = None
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    live_timeout_seconds: float = Field(default=15.0, ge=1, le=30)
    live_token_budget: int = Field(default=512, ge=1, le=4096)
    live_session_ttl_seconds: int = Field(default=1800, ge=60, le=3600)
    live_requests_per_minute: int = Field(default=5, ge=1, le=60)
    public_requests_per_minute: int = Field(default=120, ge=1, le=600)
    max_request_bytes: int = Field(default=2_000_000, ge=1024, le=10_000_000)
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )


settings = Settings()
