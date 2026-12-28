from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        # Tolerate unknown keys so stale provider variables left over from a
        # previous deployment (e.g. the retired RESEND_* / EMAIL_FROM entries)
        # do not prevent the application from starting during the migration.
        extra="ignore",
    )

    environment: str = "development"
    # Runtime connection. On Supabase, point this at the session pooler
    # endpoint (port 5432).
    database_url: str
    # Optional direct (non-pooled) connection used only by Alembic. Schema
    # migrations need session-level features that transaction poolers do not
    # support. Falls back to DATABASE_URL when unset (local Postgres).
    alembic_database_url: str | None = None
    secret_key: str
    refresh_secret_key: str
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14
    backend_cors_origins: list[str] = ["http://localhost:5173"]
    max_upload_mb: int = 20
    frontend_url: str = "http://localhost:5173"
    # Public base URL of this backend — used to build the exact OAuth
    # redirect_uri that must also be registered in the provider console.
    backend_url: str = "http://127.0.0.1:8000"

    # ---- Rate limiting ------------------------------------------------------
    # In-process, per-IP sliding-window limiter for high-risk public endpoints
    # (login, refresh, password reset, registration, contact). Off by default
    # so development/test are never throttled; enable in production via env.
    rate_limit_enabled: bool = False
    # Max requests allowed within the window per client IP per guarded path.
    rate_limit_requests: int = 30
    # Window length in seconds.
    rate_limit_window: int = 300

    # ---- Trusted hosts ------------------------------------------------------
    # Hostnames/domains allowed to reach this backend. Empty = no host filtering
    # (local development). In production set the real public host(s) to prevent
    # Host-header injection into generated URLs / OAuth redirects.
    backend_trusted_hosts: list[str] = []

    # ---- Two-factor authentication (TOTP) -----------------------------------
    # Issuer shown in authenticator apps for the otpauth:// URI.
    totp_issuer: str = "ثانوية الحسين بولانوار التأهلية"
    # Lifetime (seconds) of a login 2FA challenge token and of a pending setup.
    totp_challenge_ttl_seconds: int = 300
    # Maximum failed verification attempts allowed against a single 2FA
    # challenge before it is invalidated (counters OTP brute force).
    totp_max_attempts: int = 5
    # Number of one-time recovery codes generated on setup/regeneration.
    totp_recovery_code_count: int = 8
    # Recovery codes are shown once; their SHA-256 hashes are stored.
    # TOTP code length (RFC 6238 default).
    totp_code_length: int = 6
    # Clock-skew tolerance in number of 30-second steps (±1 window).
    totp_skew_steps: int = 1

    # Main admin bootstrap (read once by app.db.seed; never returned by any API)
    admin_email: str = ""
    admin_password: str = ""

    # OAuth providers — left empty until real credentials are provided via env.
    oauth_google_client_id: str = ""
    oauth_google_client_secret: str = ""
    oauth_facebook_client_id: str = ""
    oauth_facebook_client_secret: str = ""

    # ---- Transactional email (Brevo SMTP) ------------------------------------
    # Brevo delivers OTP / verification / password-reset emails through its
    # SMTP relay (smtp-relay.brevo.com:587, STARTTLS). SMTP_USERNAME and
    # SMTP_PASSWORD are the Brevo SMTP credentials — not the HTTPS API key.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    # Sender address registered and verified in the Brevo console.
    smtp_from_email: str = ""
    smtp_from_name: str = "ثانوية الحسين بولانوار التأهلية"
    # Non-production convenience: when True, OTP API responses also include
    # the code so local development can complete flows without a provider.
    # Never enable in production — real deployments rely on email delivery.
    email_dev_include_code: bool = False

    # Maximum image dimension (px) accepted by the media upload. Larger images
    # are rejected rather than silently stored, to bound processing and storage.
    max_image_dimension: int = 8192

    # ---- Supabase Storage (private educational documents) --------------------
    # Educational documents (PDFs, Office files, archives) are stored in a
    # PRIVATE Supabase Storage bucket and streamed to authorised users by the
    # backend. Institution/news images continue to use the local media store.
    #
    # SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are backend-only secrets. The
    # service-role key must never be exposed to the frontend or placed in the
    # Vite build. SUPABASE_ANON_KEY is reserved for a future browser-side
    # integration and is not needed by the API.
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "educational-documents"

    @property
    def supabase_storage_configured(self) -> bool:
        """True when the API can use Supabase Storage for private documents."""
        return bool(self.supabase_url and self.supabase_service_role_key and self.supabase_storage_bucket)

    # ---- Email OTP policy ----------------------------------------------------
    # Validity of a single OTP from issuance.
    otp_ttl_seconds: int = 300
    # Minimum seconds between two OTP requests for the same email + purpose.
    otp_resend_cooldown_seconds: int = 60
    # Maximum OTP issuance requests per email + purpose inside the rolling
    # window below (the window slides; it never resets on its own).
    otp_max_issuance_requests: int = 5
    # Rolling issuance window in seconds (default 1 hour).
    otp_issuance_window_seconds: int = 3600
    # Maximum failed verification attempts before the OTP is invalidated.
    otp_max_verify_attempts: int = 5

    @field_validator("backend_cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("backend_trusted_hosts", mode="before")
    @classmethod
    def parse_hosts(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [host.strip().lstrip(".") for host in value.split(",") if host.strip()]
        return [host.strip().lstrip(".") for host in value]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def secure_cookies(self) -> bool:
        """Cookies carrying auth/OAuth state must be Secure in production."""
        return self.is_production

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        """Refuse to start production with example or weak JWT secrets.

        A short or shared signing key lets anyone forge access/refresh tokens,
        so this is a hard startup failure rather than a warning.
        """
        if not self.is_production:
            return self
        weak = {
            "",
            "change-this-access-secret",
            "change-this-refresh-secret",
            "changeme",
            "secret",
            "dev-secret",
        }
        for name, value in (
            ("SECRET_KEY", self.secret_key),
            ("REFRESH_SECRET_KEY", self.refresh_secret_key),
        ):
            if len(value) < 32 or value.lower() in weak:
                raise ValueError(
                    f"{name} must be a strong random value of at least 32 characters in production"
                )
        if self.secret_key == self.refresh_secret_key:
            raise ValueError("SECRET_KEY and REFRESH_SECRET_KEY must be different")
        return self

    @model_validator(mode="after")
    def validate_production_storage(self) -> "Settings":
        """Require private object storage in production.

        The local document store is a development/test convenience only:
        Render's containers are ephemeral, so silently writing educational
        documents there would lose them on the next restart or deploy. Fail
        the production start instead of degrading silently.
        """
        if self.is_production and not self.supabase_storage_configured:
            raise ValueError(
                "SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and SUPABASE_STORAGE_BUCKET "
                "are required in production; local document storage is not durable"
            )
        return self

    @property
    def enable_hsts(self) -> bool:
        """HTTP Strict Transport Security only makes sense over guaranteed HTTPS."""
        return self.is_production

    def oauth_provider_configured(self, provider: str) -> bool:
        client_id = getattr(self, f"oauth_{provider}_client_id", "")
        client_secret = getattr(self, f"oauth_{provider}_client_secret", "")
        return bool(client_id and client_secret)


settings = Settings()
