"""FastAPI application entrypoint."""

from typing import Literal, Optional
from fastapi import FastAPI, Query

from app.db import get_conn, init_db
from app.models import SearchRequest, SearchResponse
from app.search import search_engine

app = FastAPI(
    title="AgentSearch API",
    description="Hybrid keyword + semantic search API returning ranked, cited passages for AI agents.",
    version="0.2.0",
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    search_engine.ensure_index()


@app.get("/health")
def health_check() -> dict:
    """Basic health and corpus count check."""
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS count FROM passages").fetchone()
        domains = conn.execute(
            "SELECT domain, COUNT(*) AS passages FROM passages GROUP BY domain ORDER BY passages DESC"
        ).fetchall()
    return {
        "status": "ok",
        "total_passages": row["count"] if row else 0,
        "domains": [dict(d) for d in domains],
    }


@app.post("/v1/search", response_model=SearchResponse)
def search_post(payload: SearchRequest) -> SearchResponse:
    """Hybrid keyword + semantic search returning ranked, cited passages."""
    return search_engine.search(
        query=payload.query,
        top_k=payload.top_k,
        mode=payload.mode,
        domain=payload.domain,
    )


@app.get("/v1/search", response_model=SearchResponse)
def search_get(
    q: str = Query(..., min_length=1, max_length=500, description="Search query."),
    top_k: int = Query(default=5, ge=1, le=20),
    mode: Literal["hybrid", "keyword", "semantic"] = Query(default="hybrid"),
    domain: Optional[str] = Query(default=None),
) -> SearchResponse:
    """GET convenience endpoint for hybrid search."""
    return search_engine.search(query=q, top_k=top_k, mode=mode, domain=domain)
