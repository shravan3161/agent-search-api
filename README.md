# AgentSearch API — Search API for AI Agents

- **Live Demo:** https://agent-search-api.onrender.com
- **Interactive API Docs (Swagger):** https://agent-search-api.onrender.com/docs
- **Demo Video:** https://github.com/shravan3161/agent-search-api/blob/main/Demo_Api_agent%20.mp4

A lightweight, hybrid **keyword + semantic search API** over a bounded corpus of public developer documentation, built specifically for AI agents that need **clean, ranked, and cited passages** instead of raw HTML pages.

## Features
- **Bounded Public Corpus:** Respectful ingestion pipeline (`app/ingest.py`) that strips HTML boilerplate and splits pages into ~220-word passages with section titles and source URLs across 3 public documentation sources:
  1. **FastAPI** (`fastapi.tiangolo.com`)
  2. **Pydantic** (`pydantic.dev`)
  3. **Python 3 Standard Library** (`docs.python.org`)
- **Hybrid Search Engine (`app/search.py`):**
  - **Keyword Search:** SQLite FTS5 BM25 ranking (exact symbols, error names, function signatures).
  - **Semantic Search:** Dense 128-dim TF-IDF + TruncatedSVD (LSA) vectors with cosine similarity.
  - **Score Fusion:** Weighted combination (`0.4 * keyword + 0.6 * semantic`) with `hybrid`, `keyword`, and `semantic` modes plus optional `domain` filtering.
- **Agent-First JSON & Citations:** Every result returns `relevance_score`, `keyword_score`, `semantic_score`, clean `passage` text, structured `citation` metadata, and a ready-to-use `citation_text`.
- **API Keys & Rate Limiting (`app/auth.py`):** `X-API-Key` authentication (SHA-256 hashed in SQLite), 60-second sliding-window per-key rate limits (`429 Too Many Requests` + `Retry-After` & `X-RateLimit-*` headers).
- **Web Playground & Usage Dashboard (`/`):** Single-page UI served by FastAPI with a one-click demo key generator, search playground, JSON/cURL inspector, API key manager, and live usage analytics.

---

## Local Setup

```bash
# 1. Clone and enter the repository
git clone https://github.com/shravan3161/agent-search-api.git
cd agent-search-api

# 2. Create virtual environment and install dependencies
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 3. Copy environment template
cp .env.example .env

# 4. Ingest the public documentation corpus (30 pages -> ~675 passages)
python -m app.ingest --per-source 10

# 5. Start the API + Web Dashboard
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Open **http://localhost:8000/** for the Search Playground & Usage Dashboard, or **http://localhost:8000/docs** for interactive OpenAPI/Swagger documentation.

---

## API Quickstart

### 1. Create an API Key
```bash
curl -X POST http://localhost:8000/v1/keys \
  -H "Content-Type: application/json" \
  -d '{"label": "my-ai-agent", "rate_limit_per_min": 30}'
```

### 2. Run a Hybrid Search
```bash
curl -X POST http://localhost:8000/v1/search \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_API_KEY" \
  -d '{
    "query": "how to validate JSON fields in Pydantic",
    "top_k": 3,
    "mode": "hybrid",
    "domain": "pydantic.dev"
  }'
```

---

## 30 Test Queries & Evaluation Results

Evaluated using `python -m app.eval_queries` against the 675-passage corpus:
- **Top-1 Accuracy:** **29/30 (96.7%)**
- **Top-3 Accuracy:** **30/30 (100.0%)**
- **Top-5 Accuracy:** **30/30 (100.0%)**
- **Average Latency:** **97.79 ms**

| # | Query | Expected Domain | Expected Page | Observed Rank |
|---|---|---|---|---|
| 1 | how to run background tasks after returning a response in FastAPI | `fastapi.tiangolo.com` | `/tutorial/background-tasks/` | 1 |
| 2 | how to structure bigger applications with APIRouter | `fastapi.tiangolo.com` | `/tutorial/bigger-applications/` | 1 |
| 3 | declare validation and metadata on Pydantic body fields | `fastapi.tiangolo.com` | `/tutorial/body-fields/` | 1 |
| 4 | multiple body parameters in a FastAPI path operation | `fastapi.tiangolo.com` | `/tutorial/body-multiple-params/` | 1 |
| 5 | nested Pydantic models in FastAPI request body | `fastapi.tiangolo.com` | `/tutorial/body-nested-models/` | 1 |
| 6 | partial updates with PATCH and exclude_unset | `fastapi.tiangolo.com` | `/tutorial/body-updates/` | 1 |
| 7 | how to receive a JSON request body in FastAPI | `fastapi.tiangolo.com` | `/tutorial/body/` | 1 |
| 8 | how to read cookie parameters in FastAPI | `fastapi.tiangolo.com` | `/tutorial/cookie-params/` | 1 |
| 9 | cookie parameter models in FastAPI | `fastapi.tiangolo.com` | `/tutorial/cookie-param-models/` | 1 |
| 10 | getting started with FastAPI tutorial | `fastapi.tiangolo.com` | `/tutorial/` | 1 |
| 11 | how to use field aliases in Pydantic models | `pydantic.dev` | `/concepts/alias/` | 2 |
| 12 | configure Pydantic model behavior with ConfigDict | `pydantic.dev` | `/concepts/config/` | 1 |
| 13 | Pydantic type conversion table | `pydantic.dev` | `/concepts/conversion_table/` | 1 |
| 14 | using Pydantic with Python dataclasses | `pydantic.dev` | `/concepts/dataclasses/` | 1 |
| 15 | defining Field constraints and defaults in Pydantic | `pydantic.dev` | `/concepts/fields/` | 1 |
| 16 | forward annotations and self-referencing models in Pydantic | `pydantic.dev` | `/concepts/forward_annotations/` | 1 |
| 17 | generate JSON schema from a Pydantic model | `pydantic.dev` | `/concepts/json_schema/` | 1 |
| 18 | parse and validate JSON strings directly in Pydantic | `pydantic.dev` | `/concepts/json/` | 1 |
| 19 | create BaseModel classes and validate data in Pydantic | `pydantic.dev` | `/concepts/models/` | 1 |
| 20 | experimental features in Pydantic | `pydantic.dev` | `/concepts/experimental/` | 1 |
| 21 | how to connect and execute parameterized SQL queries in sqlite3 | `docs.python.org` | `/library/sqlite3.html` | 1 |
| 22 | encode and decode JSON data with json.dumps and json.loads | `docs.python.org` | `/library/json.html` | 1 |
| 23 | writing concurrent code with asyncio coroutines | `docs.python.org` | `/library/asyncio.html` | 1 |
| 24 | object-oriented filesystem paths with Path in pathlib | `docs.python.org` | `/library/pathlib.html` | 1 |
| 25 | type hints generics and Optional in typing module | `docs.python.org` | `/library/typing.html` | 1 |
| 26 | regular expression pattern matching with re.search | `docs.python.org` | `/library/re.html` | 1 |
| 27 | formatting and parsing dates with datetime strftime | `docs.python.org` | `/library/datetime.html` | 1 |
| 28 | Counter and defaultdict in collections module | `docs.python.org` | `/library/collections.html` | 1 |
| 29 | compute SHA-256 cryptographic hashes with hashlib | `docs.python.org` | `/library/hashlib.html` | 1 |
| 30 | configure loggers and handlers with Python logging module | `docs.python.org` | `/library/logging.html` | 1 |

---

## Data Sources
All indexed content is fetched respectfully from official public developer documentation (`fastapi.tiangolo.com`, `pydantic.dev`, `docs.python.org`) with a transparent `User-Agent` header and no bypassing of access controls.

## Assumptions & Trade-offs
1. **Lightweight Semantic Vectors (TF-IDF + LSA vs. Neural Embeddings):** Uses `scikit-learn` TF-IDF + `TruncatedSVD` (128-dim) instead of PyTorch/SentenceTransformers so the entire app runs in `<150 MB` RAM on free-tier hosting (e.g., Render 512 MB) with zero external embedding API costs. In production, the `_semantic_search` method can be swapped to `fastembed` or an embedding API without changing the API contract.
2. **SQLite FTS5 + Usage Logs vs. Postgres + Redis:** A single SQLite database with WAL mode handles corpus storage, BM25 full-text search, API keys, and 60-second sliding-window rate limiting with zero external infrastructure. For multi-instance horizontal scaling, rate limiting would move to Redis and search to Postgres (`pgvector` + `tsvector`).
3. **Passage Chunking (~220 words):** Chunks are split on HTML headings (`h1`/`h2`/`h3`) and paragraph boundaries so each passage preserves section context and fits cleanly into an AI agent's prompt window.

## Pricing Idea
- **Free / Hobby:** 1,000 searches/month, 10 req/min, 1 bounded corpus (up to 1,000 passages).
- **Builder ($19/month):** 50,000 searches/month, 60 req/min, custom doc sitemaps, domain filters.
- **Scale ($99/month):** 500,000 searches/month, 300 req/min, scheduled auto-reindexing, dedicated SLA.

## AI-Tools Disclosure
Built with assistance from **Antigravity (Gemini)** for scaffolding FastAPI routes, SQLite FTS5 schema, Tailwind dashboard HTML/JS, and test-query generation. All architecture choices, code, and evaluation runs were reviewed and verified locally.
