"""Hybrid Keyword (SQLite FTS5 BM25) + Semantic (TF-IDF + LSA) search engine."""

import pickle
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import Normalizer

from app.config import KEYWORD_WEIGHT, SEMANTIC_WEIGHT, VECTOR_INDEX_PATH
from app.db import get_conn
from app.models import Citation, SearchResponse, SearchResult


def _build_fts_query(query: str) -> str:
    """Convert raw user/agent query into a safe FTS5 OR query."""
    tokens = re.findall(r"[a-zA-Z0-9_]+", query)
    if not tokens:
        return ""
    return " OR ".join(f'"{tok}"' for tok in tokens)


class HybridSearchEngine:
    """Combines SQLite FTS5 BM25 keyword search with dense LSA semantic search."""

    def __init__(self, index_path: Path = VECTOR_INDEX_PATH) -> None:
        self.index_path = index_path
        self.passage_ids: List[int] = []
        self.domains: List[str] = []
        self.pipeline = None
        self.vectors: Optional[np.ndarray] = None

    def ensure_index(self, force_rebuild: bool = False) -> None:
        """Load cached semantic index or build it from SQLite passages."""
        with get_conn() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM passages").fetchone()
            db_count = row["cnt"] if row else 0

        if db_count == 0:
            self.passage_ids = []
            self.domains = []
            self.pipeline = None
            self.vectors = None
            return

        if not force_rebuild and self.index_path.exists():
            try:
                with open(self.index_path, "rb") as f:
                    cached = pickle.load(f)
                if cached.get("count") == db_count:
                    self.passage_ids = cached["passage_ids"]
                    self.domains = cached["domains"]
                    self.pipeline = cached["pipeline"]
                    self.vectors = cached["vectors"]
                    return
            except Exception:
                pass

        self._build_index()

    def _build_index(self) -> None:
        """Fit TF-IDF + TruncatedSVD (LSA) vectors over all passages."""
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT id, domain, title, section, content FROM passages ORDER BY id ASC"
            ).fetchall()

        if not rows:
            return

        self.passage_ids = [r["id"] for r in rows]
        self.domains = [r["domain"] for r in rows]
        texts = [f"{r['title']} {r['section'] or ''} {r['content']}" for r in rows]

        vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            max_features=15000,
            stop_words="english",
            sublinear_tf=True,
        )
        n_components = min(128, max(2, len(texts) - 1))
        svd = TruncatedSVD(n_components=n_components, random_state=42)
        self.pipeline = make_pipeline(vectorizer, svd, Normalizer(copy=False))
        self.vectors = self.pipeline.fit_transform(texts).astype(np.float32)

        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.index_path, "wb") as f:
            pickle.dump(
                {
                    "count": len(self.passage_ids),
                    "passage_ids": self.passage_ids,
                    "domains": self.domains,
                    "pipeline": self.pipeline,
                    "vectors": self.vectors,
                },
                f,
            )

    def _keyword_search(self, query: str, domain: Optional[str], limit: int = 50) -> Dict[int, float]:
        """Run SQLite FTS5 BM25 search and return {passage_id: normalized_score}."""
        fts_query = _build_fts_query(query)
        if not fts_query:
            return {}

        sql = """
            SELECT p.id, bm25(passages_fts) AS rank_score
            FROM passages_fts
            JOIN passages p ON p.id = passages_fts.rowid
            WHERE passages_fts MATCH ?
        """
        params: list = [fts_query]
        if domain:
            sql += " AND p.domain = ?"
            params.append(domain)
        sql += " ORDER BY rank_score ASC LIMIT ?"
        params.append(limit)

        with get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()

        if not rows:
            return {}

        # SQLite bm25() is negative (more negative = better match)
        raw_scores = {r["id"]: max(0.0, -float(r["rank_score"])) for r in rows}
        max_s = max(raw_scores.values()) or 1.0
        return {pid: round(score / max_s, 4) for pid, score in raw_scores.items()}

    def _semantic_search(self, query: str, domain: Optional[str], limit: int = 50) -> Dict[int, float]:
        """Run cosine similarity over LSA vectors and return {passage_id: score}."""
        if self.pipeline is None or self.vectors is None or not self.passage_ids:
            return {}

        q_vec = self.pipeline.transform([query]).astype(np.float32)[0]
        sims = self.vectors @ q_vec

        if domain:
            mask = np.array([d == domain for d in self.domains], dtype=bool)
            sims = np.where(mask, sims, -1.0)

        top_indices = np.argsort(sims)[::-1][:limit]
        results: Dict[int, float] = {}
        for idx in top_indices:
            score = float(sims[idx])
            if score <= 0:
                continue
            results[self.passage_ids[idx]] = round(min(1.0, max(0.0, score)), 4)
        return results

    def search(
        self,
        query: str,
        top_k: int = 5,
        mode: str = "hybrid",
        domain: Optional[str] = None,
    ) -> SearchResponse:
        """Execute hybrid, keyword, or semantic search and return cited passages."""
        t0 = time.perf_counter()
        self.ensure_index()

        kw_scores = self._keyword_search(query, domain) if mode in ("hybrid", "keyword") else {}
        sem_scores = self._semantic_search(query, domain) if mode in ("hybrid", "semantic") else {}

        candidate_ids = set(kw_scores.keys()) | set(sem_scores.keys())
        scored: List[tuple[int, float, float, float]] = []

        for pid in candidate_ids:
            ks = kw_scores.get(pid, 0.0)
            ss = sem_scores.get(pid, 0.0)
            if mode == "keyword":
                combined = ks
            elif mode == "semantic":
                combined = ss
            else:
                combined = KEYWORD_WEIGHT * ks + SEMANTIC_WEIGHT * ss
            scored.append((pid, round(combined, 4), ks, ss))

        scored.sort(key=lambda x: x[1], reverse=True)
        top_candidates = scored[:top_k]

        results: List[SearchResult] = []
        if top_candidates:
            placeholders = ",".join("?" for _ in top_candidates)
            ids = [c[0] for c in top_candidates]
            with get_conn() as conn:
                rows = conn.execute(
                    f"SELECT id, title, url, domain, section, content, indexed_at FROM passages WHERE id IN ({placeholders})",
                    ids,
                ).fetchall()
            row_map = {r["id"]: r for r in rows}

            for rank, (pid, rel, ks, ss) in enumerate(top_candidates, start=1):
                r = row_map.get(pid)
                if not r:
                    continue
                citation = Citation(
                    title=r["title"],
                    url=r["url"],
                    domain=r["domain"],
                    section=r["section"],
                    indexed_at=r["indexed_at"],
                )
                results.append(
                    SearchResult(
                        rank=rank,
                        passage_id=pid,
                        relevance_score=rel,
                        keyword_score=ks,
                        semantic_score=ss,
                        passage=r["content"],
                        citation=citation,
                        citation_text=f"[{rank}] {r['title']} ({r['url']})",
                    )
                )

        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return SearchResponse(
            query=query,
            mode=mode,
            total_results=len(results),
            latency_ms=latency_ms,
            results=results,
        )


search_engine = HybridSearchEngine()
