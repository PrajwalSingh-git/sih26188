from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Production database. Set this to the Supabase PostgreSQL connection
    # string (prefer the Supavisor pooler connection for hosted deployments).
    # SQLite remains available only as an explicit local-development choice.
    DATABASE_URL: str = ""
    SECRET_KEY: str = "change-this-secret-in-production"
    UPLOAD_DIR: str = "./data/uploads"
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024
    MAX_IMAGE_PIXELS: int = 25_000_000
    ALLOWED_IMAGE_TYPES: str = "image/jpeg,image/png,image/webp"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12  # 12 hours
    AUTO_CREATE_TABLES: bool = False
    AUTO_SEED_DEMO: bool = False

    # Optional override for where the static frontend lives on disk. Leave
    # unset — main.py resolves this correctly relative to itself both in
    # Docker and when run directly.
    FRONTEND_DIR: str = ""

    # Cross-origin hosting (e.g. frontend on GitHub Pages, backend on Render).
    # Comma-separated list of allowed origins, e.g. "https://you.github.io".
    # Leave empty for same-origin deployment (Docker Compose default) — no
    # CORS is needed at all in that case.
    FRONTEND_ORIGINS: str = ""
    # Cross-site cookies require SameSite=None + Secure (HTTPS only). Local
    # Docker over plain http must use "lax" + secure=False, or the browser
    # will silently refuse to store the session cookie.
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"

    # Optional: enables the "AI officer briefing" feature (a plain-language
    # narration of an already-computed screening result). The risk score
    # itself is always the deterministic engine — this never feeds back into
    # scoring, so leaving it unset simply disables the narration button.
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.1-8b-instant"

    # Supabase Auth
    SUPABASE_URL: str = ""
    SUPABASE_PUBLISHABLE_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def allowed_image_types_list(self) -> list[str]:
        return [v.strip().lower() for v in self.ALLOWED_IMAGE_TYPES.split(",") if v.strip()]

    @property
    def frontend_origins_list(self) -> list[str]:
        return [o.strip() for o in self.FRONTEND_ORIGINS.split(",") if o.strip()]


settings = Settings()
