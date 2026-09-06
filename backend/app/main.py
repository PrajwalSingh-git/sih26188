from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from .database import engine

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
    if settings.AUTO_CREATE_TABLES:
        from .database import Base
        Base.metadata.create_all(bind=engine)
    if settings.AUTO_SEED_DEMO:
        seed()
    else:
        # Bootstrap built-in demo records only when the screening table is empty.
        # Existing operational data is never reseeded or overwritten.
        try:
            from sqlalchemy import inspect
            inspector = inspect(engine)
            if "screenings" in inspector.get_table_names():
                with engine.connect() as conn:
                    has_rows = conn.execute(text("SELECT EXISTS (SELECT 1 FROM screenings LIMIT 1)")).scalar()
                if not has_rows:
                    seed(seed_demo=True)
        except Exception as exc:
            print(f"[veriborder] demo bootstrap skipped: {exc}")


@app.get("/api/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok", "database": "connected"}


@app.get("/api/config")
def config():
    """Lets the frontend discover optional-feature availability without
    guessing — e.g. whether to show the AI-briefing button at all."""
    return {"ai_briefing_enabled": briefing_service.is_enabled()}


app.include_router(auth_router.router)
app.include_router(screenings_router.router)
app.include_router(admin_router.router)

# Built-in synthetic demo assets used by the React console. Keep this route
# allowlisted so arbitrary filesystem paths can never be requested.
@app.get("/samples/{name}", include_in_schema=False)
def sample_asset(name: str):
    from fastapi import HTTPException
    allowed = {"demo_genuine.png", "demo_altered.png", "face-genuine.png", "face-altered.png"}
    if name not in allowed:
        raise HTTPException(status_code=404, detail="Sample asset not found")
    asset = Path(__file__).resolve().parent / "demo_assets" / name
    if not asset.is_file():
        raise HTTPException(status_code=404, detail="Sample asset not found")
    return FileResponse(asset)

# Serve the frontend from the same origin as the API when both are deployed
# together (Docker Compose / single Render service). Resolved relative to
# this file so it works identically with or without Docker:
#   - Docker: the Vite build is copied to /frontend-dist
#   - Local: run `npm run build` in frontend so <repo>/frontend/dist exists
# FRONTEND_DIR can override this directly for unusual deployment layouts.
_default_frontend_dir = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
FRONTEND_DIR = Path(settings.FRONTEND_DIR) if settings.FRONTEND_DIR else _default_frontend_dir

# BrowserRouter deep links: serve the SPA shell for application routes.
# API endpoints remain above this layer and are never swallowed by the SPA.
if FRONTEND_DIR.is_dir():
    for _spa_path in ("/login", "/console", "/how-it-works", "/roadmap", "/supervisor", "/audit", "/admin"):
        @app.get(_spa_path, include_in_schema=False)
        def _spa_shell(_path=_spa_path):
            return FileResponse(FRONTEND_DIR / "index.html")

if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
else:
    # Don't crash the API if the frontend folder isn't where expected (e.g.
    # you're running the backend standalone against a separately-hosted
    # frontend) — just skip the mount and log where it looked.
    print(f"[veriborder] frontend directory not found at {FRONTEND_DIR} — API-only mode, static mount skipped.")
