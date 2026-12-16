"""FastAPI application entrypoint (Phase 1 skeleton)."""

from fastapi import FastAPI
from app.db import get_conn, init_db
from app.models import SearchRequest

app = FastAPI(
    title="AgentSearch API",
    description="Hybrid keyword + semantic search API returning ranked, cited passages for AI agents.",
    version="0.1.0",
)


@app.on_event("startup")
def on_startup() -> None:
    init_db()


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


@app.post("/v1/search")
def search_stub(payload: SearchRequest) -> dict:
    """Phase 1 placeholder; hybrid search will be wired in Phase 2."""
    return {
        "status": "not_implemented_yet",
        "message": "Hybrid search engine will be connected in Phase 2.",
        "received_query": payload.query,
    }
