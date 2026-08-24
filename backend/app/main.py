from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from .routers import auth as auth_router
from .routers import screenings as screenings_router
from .routers import admin as admin_router
from .services import briefing as briefing_service
from .seed import seed
from .config import settings

app = FastAPI(title="VeriBorder AI API", version="1.0.0")

# Only added when FRONTEND_ORIGINS is set (split hosting, e.g. a GitHub Pages
# frontend calling a Render-hosted backend). Same-origin deployment (Docker
# Compose default, frontend served by this app) needs no CORS at all.
if settings.frontend_origins_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.on_event("startup")
def on_startup():
    seed()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/config")
def config():
    """Lets the frontend discover optional-feature availability without
    guessing — e.g. whether to show the AI-briefing button at all."""
    return {"ai_briefing_enabled": briefing_service.is_enabled()}


app.include_router(auth_router.router)
app.include_router(screenings_router.router)
app.include_router(admin_router.router)

# Serve the frontend from the same origin as the API when both are deployed
# together (Docker Compose / single Render service). Resolved relative to
# this file so it works identically with or without Docker:
#   - Docker: this file lands at /app/app/main.py, frontend/ is copied to
#     /frontend  -> three parents up from /app/app is "/", + "frontend" = /frontend
#   - Local:  this file is at <repo>/backend/app/main.py, frontend/ is at
#     <repo>/frontend -> three parents up is <repo>, + "frontend" = <repo>/frontend
# FRONTEND_DIR can override this directly for unusual deployment layouts.
_default_frontend_dir = Path(__file__).resolve().parent.parent.parent / "frontend"
FRONTEND_DIR = Path(settings.FRONTEND_DIR) if settings.FRONTEND_DIR else _default_frontend_dir

if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
else:
    # Don't crash the API if the frontend folder isn't where expected (e.g.
    # you're running the backend standalone against a separately-hosted
    # frontend) — just skip the mount and log where it looked.
    print(f"[veriborder] frontend directory not found at {FRONTEND_DIR} — API-only mode, static mount skipped.")
