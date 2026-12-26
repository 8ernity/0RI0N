"""Configuration management for ORION services using Pydantic Settings."""

import json
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dotenv import find_dotenv, load_dotenv
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Ensure .env is loaded into os.environ for all consumers
load_dotenv(find_dotenv(usecwd=True))


_SSLMODE_TO_ASYNCPG_SSL: dict[str, str] = {
    "disable": "disable",
    "allow": "prefer",
    "prefer": "prefer",
    "require": "require",
    "verify-ca": "require",
    "verify-full": "require",
}


def normalize_database_url(url: str) -> str:
    """Normalizes Postgres connection strings to use the asyncpg driver cleanly."""
    clean = (url or "").strip()
    if clean.startswith("postgres://"):
        clean = "postgresql+asyncpg://" + clean[len("postgres://") :]
    elif clean.startswith("postgresql://"):
        clean = "postgresql+asyncpg://" + clean[len("postgresql://") :]
    elif clean.startswith("postgresql+psycopg://"):
        clean = "postgresql+asyncpg://" + clean[len("postgresql+psycopg://") :]

    if not clean.startswith("postgresql+asyncpg://") or "?" not in clean:
        return clean

    parts = urlsplit(clean)
    query_items = parse_qsl(parts.query, keep_blank_values=True)
    if not any(k in {"sslmode", "channel_binding"} for k, _ in query_items):
        return clean

    has_ssl = any(k == "ssl" for k, _ in query_items)
    filtered: list[tuple[str, str]] = []
    for key, val in query_items:
        if key == "channel_binding":
            continue
        if key == "sslmode":
            if not has_ssl:
                mapped = _SSLMODE_TO_ASYNCPG_SSL.get(val.lower())
                if mapped:
                    filtered.append(("ssl", mapped))
                    has_ssl = True
            continue
        filtered.append((key, val))

    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment))


class Settings(BaseSettings):
    """Application runtime settings matching CONFIGURATION.md."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    api_base_url: str = Field(default="http://localhost:8000", alias="API_BASE_URL")
    web_base_url: str = Field(default="http://localhost:3000", alias="WEB_BASE_URL")

    # Security & Auth
    session_secret: str = Field(default="dev-session-secret-change-in-prod", alias="SESSION_SECRET")
    csrf_secret: str = Field(default="dev-csrf-secret-change-in-prod", alias="CSRF_SECRET")
    credential_encryption_key: str = Field(default="", alias="CREDENTIAL_ENCRYPTION_KEY")
    session_cookie_secure: bool = Field(default=False, alias="SESSION_COOKIE_SECURE")
    platform_admin_token: str | None = Field(default=None, alias="PLATFORM_ADMIN_TOKEN")
    platform_admin_email: str | None = Field(default=None, alias="PLATFORM_ADMIN_EMAIL")
    allowed_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            "http://localhost:3002",
            "http://127.0.0.1:3002",
            "tauri://localhost",
            "http://tauri.localhost",
        ],
        alias="ALLOWED_ORIGINS",
    )

    # Supabase Auth
    supabase_url: str | None = Field(default=None, alias="SUPABASE_URL")
    supabase_anon_key: str | None = Field(default=None, alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str | None = Field(default=None, alias="SUPABASE_SERVICE_ROLE_KEY")
    supabase_jwt_secret: str | None = Field(default=None, alias="SUPABASE_JWT_SECRET")

    # Database & Cache
    database_url: str = Field(
        default="sqlite+aiosqlite:///./orion.db",
        alias="DATABASE_URL",
    )
    database_url_unpooled: str | None = Field(
        default=None,
        alias="DATABASE_URL_UNPOOLED",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    # Local background mode: the API process also runs the scheduler and job workers,
    # so no Redis, Celery worker or beat process is needed. Off for hosted deployments.
    embedded_worker: bool = Field(default=False, alias="ORION_EMBEDDED_WORKER")

    # GitHub App & Integration Credentials
    github_app_id: str | None = Field(default=None, alias="GITHUB_APP_ID")
    github_client_id: str | None = Field(default=None, alias="GITHUB_CLIENT_ID")
    github_client_secret: str | None = Field(default=None, alias="GITHUB_CLIENT_SECRET")
    github_private_key_path: str | None = Field(default=None, alias="GITHUB_PRIVATE_KEY_PATH")
    github_app_private_key: str | None = Field(default=None, alias="GITHUB_APP_PRIVATE_KEY")
    github_webhook_secret: str = Field(
        default="test-webhook-secret-do-not-use-in-prod",
        alias="GITHUB_WEBHOOK_SECRET",
    )
    github_installation_id: str | int | None = Field(default=None, alias="GITHUB_INSTALLATION_ID")
    github_token: str | None = Field(default=None, alias="GITHUB_TOKEN")
    github_app_slug: str = Field(default="orion-ci", alias="GITHUB_APP_SLUG")

    # Legacy GitHub aliases for compatibility
    github_app_private_key_secret_ref: str = Field(
        default="secret://local/orion-github-app-private-key",
        alias="GITHUB_APP_PRIVATE_KEY_SECRET_REF",
    )
    github_oauth_client_id: str = Field(default="dummy-client-id", alias="GITHUB_OAUTH_CLIENT_ID")
    github_oauth_client_secret_ref: str = Field(
        default="secret://local/orion-oauth-secret",
        alias="GITHUB_OAUTH_CLIENT_SECRET_REF",
    )

    # Core AI Provider Credentials
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    google_api_key: str | None = Field(default=None, alias="GOOGLE_API_KEY")
    groq_api_key: str | None = Field(default=None, alias="GROQ_API_KEY")
    openrouter_api_key: str | None = Field(default=None, alias="OPENROUTER_API_KEY")
    cloudflare_api_token: str | None = Field(default=None, alias="CLOUDFLARE_API_TOKEN")
    cloudflare_api_key: str | None = Field(default=None, alias="CLOUDFLARE_API_KEY")
    cloudflare_account_id: str | None = Field(default=None, alias="CLOUDFLARE_ACCOUNT_ID")

    # Optional AI Provider Credentials
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    deepseek_api_key: str | None = Field(default=None, alias="DEEPSEEK_API_KEY")
    cerebras_api_key: str | None = Field(default=None, alias="CEREBRAS_API_KEY")
    ollama_host: str = Field(default="http://localhost:11434", alias="OLLAMA_HOST")

    # Model Gateway & Selection
    model_provider: str = Field(default="gemini", alias="MODEL_PROVIDER")
    model_name: str | None = Field(default=None, alias="MODEL_NAME")
    model_api_key_secret_ref: str = Field(
        default="secret://local/orion-model-api-key",
        alias="MODEL_API_KEY_SECRET_REF",
    )
    enable_model_fallback: bool = Field(default=False, alias="ENABLE_MODEL_FALLBACK")

    # Sandbox
    enable_sandbox_execution: bool = Field(default=False, alias="ENABLE_SANDBOX_EXECUTION")
    sandbox_adapter: str = Field(default="local_isolated", alias="SANDBOX_ADAPTER")
    sandbox_image_digest: str = Field(default="", alias="SANDBOX_IMAGE_DIGEST")
    sandbox_egress_mode: str = Field(default="deny_by_default", alias="SANDBOX_EGRESS_MODE")
    # How a security fix is checked before its draft PR opens:
    #   "sandbox"        - ORION runs the repository tests in the isolated container runner.
    #   "github_actions" - ORION re-scans the fixed file itself and the repository's own GitHub
    #                      Actions run the tests on the draft PR. No code is executed locally.
    repair_verification: str = Field(default="sandbox", alias="ORION_REPAIR_VERIFICATION")
    # Host subprocess execution is only for explicitly trusted test fixtures.
    # Development and production must use the hardened container runner.
    sandbox_allow_local: bool = Field(default=False, alias="SANDBOX_ALLOW_LOCAL")

    # Execution Caps
    max_tool_calls_per_run: int = Field(default=80, alias="MAX_TOOL_CALLS_PER_RUN")
    max_repair_cycles: int = Field(default=3, alias="MAX_REPAIR_CYCLES")
    max_runtime_minutes: int = Field(default=45, alias="MAX_RUNTIME_MINUTES")
    max_model_cost_usd: float = Field(default=5.0, alias="MAX_MODEL_COST_USD")
    max_changed_files: int = Field(default=20, alias="MAX_CHANGED_FILES")

    # Feature Toggles (Off by default in V1)
    enable_github_write_actions: bool = Field(default=False, alias="ENABLE_GITHUB_WRITE_ACTIONS")
    max_concurrent_write_tasks_per_repo: int = Field(default=1, alias="MAX_CONCURRENT_WRITE_TASKS_PER_REPO")
    enable_dependency_scans: bool = Field(default=False, alias="ENABLE_DEPENDENCY_SCANS")
    enable_incident_triage: bool = Field(default=False, alias="ENABLE_INCIDENT_TRIAGE")
    enable_repo_sync: bool = Field(default=False, alias="ENABLE_REPO_SYNC")
    enable_issue_triage: bool = Field(default=False, alias="ENABLE_ISSUE_TRIAGE")
    enable_pr_health: bool = Field(default=False, alias="ENABLE_PR_HEALTH")
    enable_merge_readiness: bool = Field(default=False, alias="ENABLE_MERGE_READINESS")
    enable_comment_commands: bool = Field(default=False, alias="ENABLE_COMMENT_COMMANDS")
    enable_skills_and_routines: bool = Field(default=False, alias="ENABLE_SKILLS_AND_ROUTINES")
    enable_whole_repo_audit: bool = Field(default=False, alias="ENABLE_WHOLE_REPO_AUDIT")
    enable_outbound_notifications: bool = Field(default=False, alias="ENABLE_OUTBOUND_NOTIFICATIONS")
    enable_backups: bool = Field(default=False, alias="ENABLE_BACKUPS")
    enable_auto_merge: bool = Field(default=False, alias="ENABLE_AUTO_MERGE")

    # Geniffy Persistent Engineering Memory
    geniffy_enabled: bool = Field(default=False, alias="GENIFFY_ENABLED")
    geniffy_api_key: str = Field(default="", alias="GENIFFY_API_KEY")
    geniffy_environment: str = Field(default="staging", alias="GENIFFY_ENVIRONMENT")
    geniffy_base_url: str | None = Field(default=None, alias="GENIFFY_BASE_URL")
    geniffy_request_timeout_seconds: float = Field(
        default=15.0, alias="GENIFFY_REQUEST_TIMEOUT_SECONDS"
    )
    geniffy_max_retries: int = Field(default=5, alias="GENIFFY_MAX_RETRIES")

    # Subscription & Billing (prices live in the DB-backed pricing catalog; never in UI code)
    stripe_secret_key: str | None = Field(default=None, alias="STRIPE_SECRET_KEY")
    stripe_webhook_secret: str | None = Field(default=None, alias="STRIPE_WEBHOOK_SECRET")
    stripe_api_base_url: str = Field(default="https://api.stripe.com", alias="STRIPE_API_BASE_URL")
    billing_catalog_json: str | None = Field(default=None, alias="BILLING_CATALOG_JSON")
    # Local signed-in test checkout is only available outside production and can be disabled.
    billing_allow_local_checkout: bool = Field(
        default=True, alias="BILLING_ALLOW_LOCAL_CHECKOUT"
    )

    def stripe_is_configured(self) -> bool:
        """True only when Stripe has a secret key and webhook signing secret."""
        return bool(
            (self.stripe_secret_key or "").strip()
            and (self.stripe_webhook_secret or "").strip()
        )

    def local_billing_enabled(self) -> bool:
        """Local checkout is a development/test convenience, never enabled in production."""
        return bool(
            self.app_env in ("development", "test")
            and self.billing_allow_local_checkout
        )

    @field_validator("geniffy_environment")
    @classmethod
    def _check_geniffy_environment(cls, value: str) -> str:
        env = value.strip().lower()
        if not env or any(ch not in "abcdefghijklmnopqrstuvwxyz0123456789_-" for ch in env):
            raise ValueError("GENIFFY_ENVIRONMENT must contain only lowercase letters, digits, '-' or '_'.")
        return env

    @field_validator("geniffy_request_timeout_seconds")
    @classmethod
    def _check_geniffy_timeout(cls, value: float) -> float:
        if value <= 0 or value > 120:
            raise ValueError("GENIFFY_REQUEST_TIMEOUT_SECONDS must be between 0 and 120.")
        return value

    @field_validator("geniffy_max_retries")
    @classmethod
    def _check_geniffy_retries(cls, value: int) -> int:
        if value < 0 or value > 20:
            raise ValueError("GENIFFY_MAX_RETRIES must be between 0 and 20.")
        return value

    def geniffy_is_configured(self) -> bool:
        """True only when Geniffy memory is enabled and backed by an API key."""
        return bool(self.geniffy_enabled and (self.geniffy_api_key or "").strip())

    @field_validator("enable_auto_merge")
    @classmethod
    def _forbid_auto_merge(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "ENABLE_AUTO_MERGE is forbidden in ORION V1; no automatic merge capability exists."
            )
        return value

    @field_validator("repair_verification")
    @classmethod
    def _check_repair_verification(cls, value: str) -> str:
        mode = value.strip().lower()
        if mode not in ("sandbox", "github_actions"):
            raise ValueError("ORION_REPAIR_VERIFICATION must be 'sandbox' or 'github_actions'.")
        return mode

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, value: str) -> str:
        return normalize_database_url(str(value))

    @field_validator("database_url_unpooled", mode="before")
    @classmethod
    def _normalize_optional_db_url(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        return normalize_database_url(str(value))

    def migration_database_url(self) -> str:
        """Prefers direct unpooled Postgres connection for schema migrations."""
        if self.database_url.startswith("postgresql") and self.database_url_unpooled:
            return self.database_url_unpooled
        return self.database_url

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.app_env in ("staging", "production"):
            if self.session_secret == "dev-session-secret-change-in-prod":
                raise ValueError(
                    "CRITICAL: SESSION_SECRET must be configured with a secure key in staging/production."
                )
            if self.csrf_secret == "dev-csrf-secret-change-in-prod":
                raise ValueError(
                    "CRITICAL: CSRF_SECRET must be configured with a secure key in staging/production."
                )
            if self.github_webhook_secret == "test-webhook-secret-do-not-use-in-prod" and (
                self.github_app_id or self.github_client_secret
            ):
                raise ValueError(
                    "CRITICAL: GITHUB_WEBHOOK_SECRET must be configured with a secure key in staging/production."
                )
            if not self.session_cookie_secure:
                raise ValueError("CRITICAL: SESSION_COOKIE_SECURE must be True in staging/production.")
            if not self.credential_encryption_key:
                raise ValueError(
                    "CRITICAL: CREDENTIAL_ENCRYPTION_KEY must be a dedicated key in staging/production "
                    "(it must not be derived from SESSION_SECRET)."
                )
            if self.enable_sandbox_execution:
                if self.sandbox_adapter != "docker":
                    raise ValueError(
                        "CRITICAL: Sandbox execution in staging/production requires SANDBOX_ADAPTER=docker; "
                        "host execution of untrusted repository code is prohibited."
                    )
                if not self.sandbox_image_digest:
                    raise ValueError(
                        "CRITICAL: Sandbox execution in staging/production requires a pinned "
                        "SANDBOX_IMAGE_DIGEST (registry/image@sha256:<digest>)."
                    )
            if self.geniffy_enabled and not (self.geniffy_api_key or "").strip():
                raise ValueError(
                    "CRITICAL: GENIFFY_API_KEY must be configured when GENIFFY_ENABLED=true in staging/production."
                )
            if self.stripe_secret_key and not (self.stripe_webhook_secret or "").strip():
                raise ValueError(
                    "CRITICAL: STRIPE_WEBHOOK_SECRET must be configured when Stripe billing is enabled "
                    "in staging/production."
                )
        return self


@lru_cache(maxsize=4)
def _settings_with_github(credentials: str) -> Settings:
    return Settings(**json.loads(credentials))


class SettingsProvider:
    def __call__(self) -> Settings:
        from orion_api.services.github_setup_store import load_credentials

        credentials = {k: v for k, v in load_credentials().items() if k.startswith("GITHUB_")}
        return _settings_with_github(json.dumps(credentials, sort_keys=True))

    def cache_clear(self) -> None:
        _settings_with_github.cache_clear()


get_settings = SettingsProvider()
