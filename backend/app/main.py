"""FastAPI entry point: `uvicorn app.main:app` from the backend/ folder."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT_DIR, get_settings
from .db import init_db
from .routers import blocklist, control, jobs, profile
from .services.actionlog import setup_logging
from .services.worker import worker

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    init_db()
    if get_settings().enable_scheduler:
        worker.start()
    yield
    worker.shutdown()


app = FastAPI(title="JobPilot", version="1.0.0", lifespan=lifespan)

for r in (profile.router, blocklist.router, jobs.router, control.router):
    app.include_router(r)

app.mount("/screenshots", StaticFiles(directory=str(get_settings().screenshots_dir)), name="screenshots")


@app.get("/api/health")
def health():
    return {"ok": True}


# Serve the built dashboard (npm run build) from the same origin. During development use Vite's
# dev server instead (it proxies /api to this app).
if FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file() and FRONTEND_DIST.resolve() in candidate.resolve().parents:
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
