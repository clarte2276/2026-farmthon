"""Local-only observability for the currently authenticated browser session."""

from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request

from agent.config import get_langsmith_project, is_langsmith_enabled
from agent.graph import get_planable_graph
from agent.ontology_store import get_ontology_store
from back.services.demo_trace import read_events
from back.session_access import get_cookie_session_id

router = APIRouter(prefix="/api/v1/demo", tags=["local demo"])
_EPOCH = uuid4().hex


@router.get("/trace")
async def demo_trace(request: Request, after: int = Query(0, ge=0), scope: str = ""):
    try:
        session_id = get_cookie_session_id(request)
    except HTTPException:
        session_id = None
    current_scope = f"{_EPOCH}:{session_id}" if session_id else ""
    seq, events = read_events(session_id, after if scope == current_scope else 0) if session_id else (0, [])
    return {
        "scope": current_scope,
        "cursor": seq,
        "events": events,
        "langsmith_enabled": is_langsmith_enabled(),
        "project": get_langsmith_project(),
    }


@router.get("/graph")
async def demo_graph():
    graph = get_planable_graph().get_graph()
    store = get_ontology_store()
    stats = {
        **store.stats(),
        "nhis_devices": sum(1 for d in store.devices if d["subclass"] == "NHISInsuredDevice"),
        "kead_devices": sum(1 for d in store.devices if d["subclass"] == "KEADWorkDevice"),
        "mohw_devices": sum(1 for d in store.devices if d["subclass"] == "MOHWGrantDevice"),
    }
    return {
        "nodes": list(graph.nodes),
        "edges": [{"source": edge.source, "target": edge.target, "conditional": edge.conditional}
                  for edge in graph.edges],
        "ontology_stats": stats,
    }
