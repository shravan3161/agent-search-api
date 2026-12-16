"""FastAPI application entrypoint."""

from pathlib import Path
from typing import Literal, Optional
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from app.auth import (
    clear_usage_logs,
    create_api_key,
    delete_api_key,
    get_usage_summary,
    list_api_keys,
    log_usage,
    revoke_api_key,
    verify_and_rate_limit,
)
from app.db import get_conn, init_db
from app.ingest import run_ingestion
from app.models import ApiKeyCreateRequest, ApiKeyResponse, SearchRequest, SearchResponse
from app.search import search_engine

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="AgentSearch API",
    description="Hybrid keyword + semantic search API returning ranked, cited passages for AI agents.",
    version="0.4.0",
)


@app.get("/", include_in_schema=False)
def serve_dashboard() -> FileResponse:
    """Serve the Search Playground & Usage Dashboard."""
    return FileResponse(STATIC_DIR / "index.html")


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM passages").fetchone()
    if not row or row["cnt"] == 0:
        run_ingestion(per_source_limit=10, clear_existing=False)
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
def search_post(
    payload: SearchRequest,
    api_key_info: dict = Depends(verify_and_rate_limit),
) -> SearchResponse:
    """Hybrid keyword + semantic search returning ranked, cited passages."""
    res = search_engine.search(
        query=payload.query,
        top_k=payload.top_k,
        mode=payload.mode,
        domain=payload.domain,
    )
    log_usage(
        key_id=api_key_info["id"],
        endpoint="/v1/search",
        query=payload.query,
        mode=payload.mode,
        status_code=200,
        latency_ms=res.latency_ms,
    )
    return res


@app.get("/v1/search", response_model=SearchResponse)
def search_get(
    q: str = Query(..., min_length=1, max_length=500, description="Search query."),
    top_k: int = Query(default=5, ge=1, le=20),
    mode: Literal["hybrid", "keyword", "semantic"] = Query(default="hybrid"),
    domain: Optional[str] = Query(default=None),
    api_key_info: dict = Depends(verify_and_rate_limit),
) -> SearchResponse:
    """GET convenience endpoint for hybrid search."""
    res = search_engine.search(query=q, top_k=top_k, mode=mode, domain=domain)
    log_usage(
        key_id=api_key_info["id"],
        endpoint="/v1/search",
        query=q,
        mode=mode,
        status_code=200,
        latency_ms=res.latency_ms,
    )
    return res


@app.post("/v1/keys", response_model=ApiKeyResponse, status_code=201)
def create_key(payload: ApiKeyCreateRequest) -> ApiKeyResponse:
    """Create a new API key with a configurable per-minute rate limit."""
    created = create_api_key(label=payload.label, rate_limit_per_min=payload.rate_limit_per_min)
    return ApiKeyResponse(**created)


@app.get("/v1/keys")
def get_keys() -> dict:
    """List all API keys and their request counts."""
    return {"keys": list_api_keys()}


@app.get("/v1/corpus")
def corpus_overview() -> dict:
    """List indexed documentation pages grouped by domain so users know what is searchable."""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT domain, title, url, COUNT(*) AS passages
            FROM passages
            GROUP BY domain, url, title
            ORDER BY domain ASC, title ASC
            """
        ).fetchall()
    return {"pages": [dict(r) for r in rows]}


@app.delete("/v1/keys/{key_id}")
def remove_key(key_id: int, permanent: bool = Query(default=False)) -> dict:
    """Revoke an API key, or permanently delete it when permanent=true."""
    if permanent:
        if not delete_api_key(key_id):
            raise HTTPException(status_code=404, detail="API key not found.")
        return {"status": "deleted", "key_id": key_id}
    if not revoke_api_key(key_id):
        raise HTTPException(status_code=404, detail="API key not found.")
    return {"status": "revoked", "key_id": key_id}


@app.get("/v1/usage")
def usage_stats() -> dict:
    """Return aggregated usage metrics, top queries, and recent logs."""
    return get_usage_summary()


@app.delete("/v1/usage")
def reset_usage() -> dict:
    """Clear all usage logs."""
    removed = clear_usage_logs()
    return {"status": "cleared", "deleted_rows": removed}
