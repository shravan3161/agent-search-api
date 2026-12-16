"""Pydantic schemas for the Agent-Friendly Search API."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    """Search query payload sent by an AI agent or user."""

    query: str = Field(..., min_length=1, max_length=500, description="Natural language or keyword query.")
    top_k: int = Field(default=5, ge=1, le=20, description="Number of ranked passages to return.")
    mode: Literal["hybrid", "keyword", "semantic"] = Field(
        default="hybrid",
        description="Search mode: hybrid (keyword + semantic), keyword only, or semantic only.",
    )
    domain: Optional[str] = Field(
        default=None,
        description="Optional domain filter (e.g. 'fastapi.tiangolo.com').",
    )


class Citation(BaseModel):
    """Structured source citation for agent grounding."""

    title: str
    url: str
    domain: str
    section: Optional[str] = None
    indexed_at: str


class SearchResult(BaseModel):
    """Single ranked passage returned to an AI agent."""

    rank: int
    passage_id: int
    relevance_score: float = Field(..., description="Normalized combined relevance score (0.0 to 1.0).")
    keyword_score: float = Field(..., description="Normalized BM25 keyword score (0.0 to 1.0).")
    semantic_score: float = Field(..., description="Normalized semantic similarity score (0.0 to 1.0).")
    passage: str = Field(..., description="Clean text passage ready for LLM context.")
    citation: Citation
    citation_text: str = Field(..., description="Ready-to-use inline citation string.")


class SearchResponse(BaseModel):
    """Top-level response for /v1/search."""

    query: str
    mode: str
    total_results: int
    latency_ms: float
    results: List[SearchResult]


class ApiKeyCreateRequest(BaseModel):
    """Request to create a new API key."""

    label: str = Field(..., min_length=1, max_length=60, description="Human-readable label for the agent/app.")
    rate_limit_per_min: int = Field(default=15, ge=1, le=15, description="Max requests per minute (capped at 15).")


class ApiKeyResponse(BaseModel):
    """API key details returned upon creation."""

    id: int
    label: str
    api_key: str
    key_prefix: str
    rate_limit_per_min: int
    created_at: str
