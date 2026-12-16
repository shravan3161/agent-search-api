"""API key management, sliding-window rate limiting, and usage logging."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import Header, HTTPException, Request, Response

from app.config import DEFAULT_RATE_LIMIT_PER_MIN
from app.db import get_conn


def hash_api_key(raw_key: str) -> str:
    """Return SHA-256 hex digest of an API key."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def create_api_key(label: str, rate_limit_per_min: int = DEFAULT_RATE_LIMIT_PER_MIN) -> Dict:
    """Generate a new API key, store its hash in SQLite, and return the raw key once."""
    raw_key = f"sk_agent_{secrets.token_urlsafe(24)}"
    key_hash = hash_api_key(raw_key)
    key_prefix = raw_key[:16]
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO api_keys (label, key_hash, key_prefix, rate_limit_per_min, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (label, key_hash, key_prefix, rate_limit_per_min, now_iso),
        )
        conn.commit()
        key_id = cur.lastrowid

    return {
        "id": key_id,
        "label": label,
        "api_key": raw_key,
        "key_prefix": key_prefix,
        "rate_limit_per_min": rate_limit_per_min,
        "created_at": now_iso,
    }


def list_api_keys() -> List[Dict]:
    """List all API keys (without exposing hashes) along with total request counts."""
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT k.id, k.label, k.key_prefix, k.rate_limit_per_min, k.is_active, k.created_at,
                   COUNT(u.id) AS total_requests
            FROM api_keys k
            LEFT JOIN usage_logs u ON u.key_id = k.id
            GROUP BY k.id
            ORDER BY k.id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def revoke_api_key(key_id: int) -> bool:
    """Deactivate an API key by ID."""
    with get_conn() as conn:
        cur = conn.execute("UPDATE api_keys SET is_active = 0 WHERE id = ?", (key_id,))
        conn.commit()
        return cur.rowcount > 0


def delete_api_key(key_id: int) -> bool:
    """Permanently delete an API key and its associated usage logs."""
    with get_conn() as conn:
        conn.execute("DELETE FROM usage_logs WHERE key_id = ?", (key_id,))
        cur = conn.execute("DELETE FROM api_keys WHERE id = ?", (key_id,))
        conn.commit()
        return cur.rowcount > 0


def clear_usage_logs() -> int:
    """Delete all usage log entries and return the number of rows removed."""
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM usage_logs")
        conn.commit()
        return cur.rowcount


def log_usage(
    key_id: Optional[int],
    endpoint: str,
    query: Optional[str],
    mode: Optional[str],
    status_code: int,
    latency_ms: float,
) -> None:
    """Record an API request in usage_logs."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO usage_logs (key_id, endpoint, query, mode, status_code, latency_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (key_id, endpoint, query, mode, status_code, latency_ms, now_iso),
        )
        conn.commit()


def verify_and_rate_limit(
    request: Request,
    response: Response,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> Dict:
    """Validate X-API-Key (or ?api_key= query param) and enforce per-minute rate limits."""
    raw_key = x_api_key or request.query_params.get("api_key")
    if not raw_key:
        raise HTTPException(
            status_code=401,
            detail="Missing API key. Pass it in the 'X-API-Key' header.",
        )

    key_hash = hash_api_key(raw_key)
    with get_conn() as conn:
        key_row = conn.execute(
            "SELECT id, label, key_prefix, rate_limit_per_min, is_active FROM api_keys WHERE key_hash = ?",
            (key_hash,),
        ).fetchone()

    if not key_row or not key_row["is_active"]:
        raise HTTPException(status_code=401, detail="Invalid or revoked API key.")

    limit = int(key_row["rate_limit_per_min"])
    window_start = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()

    with get_conn() as conn:
        cnt_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM usage_logs
            WHERE key_id = ? AND created_at >= ? AND status_code < 429
            """,
            (key_row["id"], window_start),
        ).fetchone()
        used = int(cnt_row["cnt"]) if cnt_row else 0

    if used >= limit:
        log_usage(
            key_id=key_row["id"],
            endpoint=request.url.path,
            query=request.query_params.get("q"),
            mode=request.query_params.get("mode"),
            status_code=429,
            latency_ms=0.0,
        )
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({limit} requests/minute). Try again shortly.",
            headers={
                "Retry-After": "60",
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    remaining = max(0, limit - used - 1)
    response.headers["X-RateLimit-Limit"] = str(limit)
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    return dict(key_row)


def get_usage_summary() -> Dict:
    """Aggregate usage metrics, top queries, and recent request logs for the dashboard."""
    with get_conn() as conn:
        totals = conn.execute(
            """
            SELECT
                COUNT(*) AS total_requests,
                SUM(CASE WHEN status_code = 200 THEN 1 ELSE 0 END) AS success_requests,
                SUM(CASE WHEN status_code = 429 THEN 1 ELSE 0 END) AS rate_limited_requests,
                ROUND(AVG(CASE WHEN status_code = 200 THEN latency_ms END), 2) AS avg_latency_ms
            FROM usage_logs
            """
        ).fetchone()

        top_queries = conn.execute(
            """
            SELECT query, COUNT(*) AS hits, ROUND(AVG(latency_ms), 2) AS avg_latency_ms
            FROM usage_logs
            WHERE query IS NOT NULL AND query != ''
            GROUP BY query
            ORDER BY hits DESC
            LIMIT 10
            """
        ).fetchall()

        recent_logs = conn.execute(
            """
            SELECT u.id, COALESCE(k.label, 'unknown') AS key_label, u.endpoint, u.query,
                   u.mode, u.status_code, u.latency_ms, u.created_at
            FROM usage_logs u
            LEFT JOIN api_keys k ON k.id = u.key_id
            ORDER BY u.id DESC
            LIMIT 25
            """
        ).fetchall()

    return {
        "summary": {
            "total_requests": totals["total_requests"] or 0,
            "success_requests": totals["success_requests"] or 0,
            "rate_limited_requests": totals["rate_limited_requests"] or 0,
            "avg_latency_ms": totals["avg_latency_ms"] or 0.0,
        },
        "top_queries": [dict(r) for r in top_queries],
        "recent_logs": [dict(r) for r in recent_logs],
    }
