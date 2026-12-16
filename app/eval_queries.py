"""Evaluate HybridSearchEngine on 30 representative developer/agent queries."""

from typing import List, Tuple
from app.search import search_engine

# (query, expected_domain, expected_url_substring)
TEST_QUERIES: List[Tuple[str, str, str]] = [
    # FastAPI (10)
    ("how to run background tasks after returning a response in FastAPI", "fastapi.tiangolo.com", "/tutorial/background-tasks/"),
    ("how to structure bigger applications with APIRouter", "fastapi.tiangolo.com", "/tutorial/bigger-applications/"),
    ("declare validation and metadata on Pydantic body fields", "fastapi.tiangolo.com", "/tutorial/body-fields/"),
    ("multiple body parameters in a FastAPI path operation", "fastapi.tiangolo.com", "/tutorial/body-multiple-params/"),
    ("nested Pydantic models in FastAPI request body", "fastapi.tiangolo.com", "/tutorial/body-nested-models/"),
    ("partial updates with PATCH and exclude_unset", "fastapi.tiangolo.com", "/tutorial/body-updates/"),
    ("how to receive a JSON request body in FastAPI", "fastapi.tiangolo.com", "/tutorial/body/"),
    ("how to read cookie parameters in FastAPI", "fastapi.tiangolo.com", "/tutorial/cookie-params/"),
    ("cookie parameter models in FastAPI", "fastapi.tiangolo.com", "/tutorial/cookie-param-models/"),
    ("getting started with FastAPI tutorial", "fastapi.tiangolo.com", "/tutorial/"),
    # Pydantic (10)
    ("how to use field aliases in Pydantic models", "pydantic.dev", "/concepts/alias/"),
    ("configure Pydantic model behavior with ConfigDict", "pydantic.dev", "/concepts/config/"),
    ("Pydantic type conversion table", "pydantic.dev", "/concepts/conversion_table/"),
    ("using Pydantic with Python dataclasses", "pydantic.dev", "/concepts/dataclasses/"),
    ("defining Field constraints and defaults in Pydantic", "pydantic.dev", "/concepts/fields/"),
    ("forward annotations and self-referencing models in Pydantic", "pydantic.dev", "/concepts/forward_annotations/"),
    ("generate JSON schema from a Pydantic model", "pydantic.dev", "/concepts/json_schema/"),
    ("parse and validate JSON strings directly in Pydantic", "pydantic.dev", "/concepts/json/"),
    ("create BaseModel classes and validate data in Pydantic", "pydantic.dev", "/concepts/models/"),
    ("experimental features in Pydantic", "pydantic.dev", "/concepts/experimental/"),
    # Python Standard Library (10)
    ("how to connect and execute parameterized SQL queries in sqlite3", "docs.python.org", "/library/sqlite3.html"),
    ("encode and decode JSON data with json.dumps and json.loads", "docs.python.org", "/library/json.html"),
    ("writing concurrent code with asyncio coroutines", "docs.python.org", "/library/asyncio.html"),
    ("object-oriented filesystem paths with Path in pathlib", "docs.python.org", "/library/pathlib.html"),
    ("type hints generics and Optional in typing module", "docs.python.org", "/library/typing.html"),
    ("regular expression pattern matching with re.search", "docs.python.org", "/library/re.html"),
    ("formatting and parsing dates with datetime strftime", "docs.python.org", "/library/datetime.html"),
    ("Counter and defaultdict in collections module", "docs.python.org", "/library/collections.html"),
    ("compute SHA-256 cryptographic hashes with hashlib", "docs.python.org", "/library/hashlib.html"),
    ("configure loggers and handlers with Python logging module", "docs.python.org", "/library/logging.html"),
]


def run_eval() -> None:
    search_engine.ensure_index()
    top1_hits = 0
    top3_hits = 0
    top5_hits = 0
    latencies: List[float] = []

    print(f"{'#':<3} {'Top5':<5} {'Rank':<5} {'Score':<7} {'ms':<7} {'Query'}")
    print("-" * 80)

    for idx, (query, exp_domain, exp_substr) in enumerate(TEST_QUERIES, start=1):
        res = search_engine.search(query=query, top_k=5, mode="hybrid")
        latencies.append(res.latency_ms)

        hit_rank = None
        top_score = res.results[0].relevance_score if res.results else 0.0
        for r in res.results:
            if r.citation.domain == exp_domain and exp_substr in r.citation.url:
                hit_rank = r.rank
                break

        if hit_rank == 1:
            top1_hits += 1
        if hit_rank is not None and hit_rank <= 3:
            top3_hits += 1
        if hit_rank is not None and hit_rank <= 5:
            top5_hits += 1

        status = "PASS" if hit_rank is not None else "MISS"
        rank_str = str(hit_rank) if hit_rank is not None else "-"
        print(f"{idx:<3} {status:<5} {rank_str:<5} {top_score:<7.4f} {res.latency_ms:<7.2f} {query[:48]}")

    total = len(TEST_QUERIES)
    avg_ms = sum(latencies) / total if total else 0.0
    print("-" * 80)
    print(f"Top-1 Accuracy: {top1_hits}/{total} ({top1_hits / total * 100:.1f}%)")
    print(f"Top-3 Accuracy: {top3_hits}/{total} ({top3_hits / total * 100:.1f}%)")
    print(f"Top-5 Accuracy: {top5_hits}/{total} ({top5_hits / total * 100:.1f}%)")
    print(f"Avg Latency:    {avg_ms:.2f} ms")


if __name__ == "__main__":
    run_eval()
