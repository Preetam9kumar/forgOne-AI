import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.routers import (
    eligibility,
    eval as eval_router,
    explain,
    ingest as ingest_router,
    monitoring as monitoring_router,
    rankings,
    runs as runs_router,
    s2a as s2a_router,
)
from app.config import settings
from app.db import get_db, init_db
from app.ingest.pipeline import get_latest_run_id
from app.logging_config import configure_logging
from app.metrics import metrics


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    init_db()
    yield


app = FastAPI(
    title="ForgeOne AI — Manufacturing Decision Copilot",
    description=(
        "Decision support only. No supplier is contacted, approved, "
        "or ordered from through this API."
    ),
    version="0.2.0",
    lifespan=lifespan,
)

# CORS is intentionally restrictive by default; allow origins can be configured
# via ALLOWED_ORIGINS in production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def record_request_metrics(request: Request, call_next):
    start_time = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed = time.perf_counter() - start_time
        metrics.record_request(500, elapsed)
        raise
    elapsed = time.perf_counter() - start_time
    metrics.record_request(response.status_code, elapsed)
    return response


@app.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database connection unavailable") from exc
    return {
        "status": "ok",
        "retriever_mode": settings.retriever_mode,
        "auth_mode": settings.auth_mode,
        "llm_mode": "gemini" if settings.gemini_enabled else "offline_echo",
        "latest_run_id": get_latest_run_id(db),
    }


app.include_router(eligibility.router)
app.include_router(rankings.router)
app.include_router(explain.router)
app.include_router(ingest_router.router)
app.include_router(monitoring_router.router)
app.include_router(eval_router.router)
app.include_router(runs_router.router)
app.include_router(s2a_router.router)
