"""Runtime configuration. Everything has a zero-cost local default."""
from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JOBBR_", env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    # sqlite for zero-dependency local installs; postgresql+psycopg://… (with pgvector) for Docker/self-hosting.
    database_url: str = ""
    redis_url: str = ""  # empty → in-process queue (single machine, no Redis needed)
    ollama_url: str = "http://localhost:11434"
    secret_key: str = ""  # base64 Fernet key; generated into data_dir on first run when empty
    public_url: str = "http://localhost:3000"  # frontend origin, used for OAuth redirects and CORS
    api_url: str = "http://localhost:8000"
    host: str = "127.0.0.1"  # bind address for `python -m jobbr.main`; Docker sets 0.0.0.0
    port: int = 8000
    session_days: int = 30
    cookie_secure: bool = False
    enable_mock_portal: bool = True  # simulated employer career portal for safe end-to-end testing
    run_migrations: bool = True
    inline_worker: bool = True  # run the background worker inside the API process when no Redis is configured
    scheduler_interval_s: int = 300
    http_user_agent: str = "jobbr/0.1 (+self-hosted job search assistant)"
    source_min_interval_s: float = 1.0  # polite per-host delay for public job feeds
    browser_headless: bool = True
    browser_executable: str = ""  # optional explicit Chromium path
    # OAuth apps are created by the self-hoster (free); leave empty to hide those integrations.
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    usajobs_email: str = ""
    usajobs_key: str = ""
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""

    @property
    def db_url(self) -> str:
        if self.database_url:
            url = self.database_url
            if url.startswith("postgres://"):
                url = "postgresql+psycopg://" + url[len("postgres://"):]
            elif url.startswith("postgresql://"):
                url = "postgresql+psycopg://" + url[len("postgresql://"):]
            return url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'jobbr.db').resolve()}"

    @property
    def files_dir(self) -> Path:
        p = self.data_dir / "files"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def fernet_key(self) -> bytes:
        if self.secret_key:
            return self.secret_key.encode()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        f = self.data_dir / "secret.key"
        if not f.exists():
            from cryptography.fernet import Fernet

            f.write_bytes(Fernet.generate_key())
            f.chmod(0o600)
        return f.read_bytes().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()


def new_token(n: int = 32) -> str:
    return secrets.token_urlsafe(n)
