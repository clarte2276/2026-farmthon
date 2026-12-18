"""Planable FastAPI entry point with lifespan ontology preload, CORS, and /health."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from agent.config import has_valid_openrouter_key, is_langsmith_enabled
from agent.graph import get_planable_graph
from agent.ontology_store import get_ontology_store
from back.config import settings
from back.database import AsyncSessionLocal, init_db
from back.routers import agent as agent_router
from back.routers import meta as meta_router
from back.routers import plans as plans_router
from back.routers import sessions as sessions_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    # Preload OWL 2 ontology (3,181 individuals, 1,628 policy chunks) & LangGraph once at startup
    get_ontology_store()
    get_planable_graph()
    yield


app = FastAPI(
    title="Planable (플랜에이블) API",
    version="1.0.0",
    description="2026-farmthon 장애인 개인예산 모의계획 FastAPI + LangGraph Neuro-Symbolic 서버",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list or ["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def custom_http_exception_handler(_request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "error_code" in exc.detail:
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={"error_code": f"HTTP_{exc.status_code}", "message": str(exc.detail)},
    )


app.include_router(meta_router.router)
app.include_router(sessions_router.router)
app.include_router(agent_router.router)
app.include_router(plans_router.router)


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
