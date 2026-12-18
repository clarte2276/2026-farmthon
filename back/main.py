"""Planable API lifecycle, privacy controls and internal readiness check."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agent.config import has_valid_openrouter_key, is_langsmith_enabled
from agent.graph import get_planable_graph
from agent.ontology_store import get_ontology_store
from back.config import settings
from back.database import AsyncSessionLocal, init_db, purge_expired_data
from back.routers import agent as agent_router
from back.routers import meta as meta_router
from back.routers import plans as plans_router
from back.routers import sessions as sessions_router
from back.routers import demo as demo_router


logger = logging.getLogger(__name__)


async def purge_periodically():
    while True:
        await asyncio.sleep(3600)
        try:
            await purge_expired_data()
        except Exception as exc:
            logger.error("Expired data cleanup failed (%s)", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await purge_expired_data()
    get_ontology_store()
    get_planable_graph()
    app.state.write_locks = [asyncio.Lock() for _ in range(64)]
    purger = asyncio.create_task(purge_periodically())
    try:
        yield
    finally:
        purger.cancel()
        with suppress(asyncio.CancelledError):
            await purger


app = FastAPI(
    title="온토리 (Ontori) API",
    version="1.0.0",
    description="2026-farmthon 장애인 개인예산 모의계획 FastAPI + LangGraph Neuro-Symbolic 서버",
    lifespan=lifespan,
    openapi_url=None if settings.production else "/openapi.json",
)


@app.middleware("http")
async def api_security(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    origin = request.headers.get("origin")
    if settings.production and request.method not in {"GET", "HEAD", "OPTIONS"} and (
        request.headers.get("sec-fetch-site") == "cross-site"
        or (origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}")
    ):
        response = JSONResponse({"error_code": "INVALID_ORIGIN", "message": "허용되지 않는 요청입니다."}, status_code=403)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


if settings.production:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list, www_redirect=False)
elif settings.cors_origin_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type"],
    )


@app.exception_handler(RequestValidationError)
async def invalid_request_handler(_request: Request, _exc: RequestValidationError):
    return JSONResponse(
        {"error_code": "INVALID_REQUEST", "message": "입력값을 확인해 주세요."},
        status_code=422,
    )


@app.exception_handler(HTTPException)
async def custom_http_exception_handler(_request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "error_code" in exc.detail:
        return JSONResponse(status_code=exc.status_code, content=exc.detail, headers=exc.headers)
    return JSONResponse(
        status_code=exc.status_code,
        content={"error_code": f"HTTP_{exc.status_code}", "message": str(exc.detail)},
        headers=exc.headers,
    )


app.include_router(meta_router.router)
app.include_router(sessions_router.router)
app.include_router(agent_router.router)
app.include_router(plans_router.router)
if not settings.production:
    app.include_router(demo_router.router)


@app.get("/health", tags=["system"])
async def health_check():
    db_ok = False
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False

    store = get_ontology_store()
    stats = store.stats()
    if settings.production:
        ready = db_ok and stats["total_individuals"] > 0
        return JSONResponse({"status": "ok" if ready else "degraded"}, status_code=200 if ready else 503)
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "ontology": {
            "loaded": stats["total_individuals"] > 0,
            "total_individuals": stats["total_individuals"],
            "total_edges": stats["total_edges"],
            "regions": stats["regions"],
            "pilot_regions_r1": stats["pilot_regions_r1"],
            "high_livability_regions_r2": stats["high_livability_regions_r2"],
            "moderate_gap_regions_r3": stats["moderate_gap_regions_r3"],
            "inspection_devices_r4": stats["inspection_devices_r4"],
            "low_income_zero_devices_r5": stats["low_income_zero_devices_r5"],
            "high_cost_preapproval_r6": stats["high_cost_preapproval_r6"],
            "coverage_gap_types_r7": stats["coverage_gap_types_r7"],
            "pilot_beneficiaries_r8": stats["pilot_beneficiaries_r8"],
            "devices": stats["devices"],
            "services": stats["services"],
            "poi_clusters": stats["poi_clusters"],
            "policy_chunks": stats["policy_chunks"],
        },
        "llm": {
            "openrouter_configured": has_valid_openrouter_key(),
            "langsmith_enabled": is_langsmith_enabled(),
        },
    }
