from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Defaults here favor "just works with no extra setup" for running
    # without Docker: SQLite needs no server, and a relative upload path
    # needs no special permissions. Docker Compose and render.yaml both
    # explicitly set these to Postgres / absolute paths — this default only
    # matters when you run the backend directly.
    DATABASE_URL: str = "sqlite:///./veriborder.db"
    SECRET_KEY: str = "change-this-secret-in-production"
    UPLOAD_DIR: str = "./data/uploads"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12  # 12 hours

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

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def frontend_origins_list(self) -> list[str]:
        return [o.strip() for o in self.FRONTEND_ORIGINS.split(",") if o.strip()]


settings = Settings()
