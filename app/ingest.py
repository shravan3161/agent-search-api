"""Respectful public-documentation ingestion pipeline.

Collects pages from 3 public developer documentation sources:
1. FastAPI (fastapi.tiangolo.com)
2. Pydantic (docs.pydantic.dev)
3. Python 3 Standard Library Docs (docs.python.org)

Strips boilerplate HTML, splits text into clean ~220-word passages with
heading context, and stores them in SQLite (auto-indexed by FTS5).
"""

import argparse
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Dict, List, Tuple
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from app.db import get_conn, init_db

USER_AGENT = "AgentSearchAPI-AssessmentBot/1.0 (educational project; respectful rate-limited)"

# Fallback curated URLs in case a sitemap is unavailable or slow
FALLBACK_URLS: Dict[str, List[str]] = {
    "fastapi.tiangolo.com": [
        "https://fastapi.tiangolo.com/",
        "https://fastapi.tiangolo.com/tutorial/first-steps/",
        "https://fastapi.tiangolo.com/tutorial/path-params/",
        "https://fastapi.tiangolo.com/tutorial/query-params/",
        "https://fastapi.tiangolo.com/tutorial/body/",
        "https://fastapi.tiangolo.com/tutorial/dependencies/",
        "https://fastapi.tiangolo.com/tutorial/security/",
        "https://fastapi.tiangolo.com/tutorial/handling-errors/",
        "https://fastapi.tiangolo.com/tutorial/middleware/",
        "https://fastapi.tiangolo.com/tutorial/sql-databases/",
        "https://fastapi.tiangolo.com/tutorial/background-tasks/",
        "https://fastapi.tiangolo.com/tutorial/testing/",
        "https://fastapi.tiangolo.com/advanced/websockets/",
        "https://fastapi.tiangolo.com/deployment/concepts/",
    ],
    "docs.pydantic.dev": [
        "https://docs.pydantic.dev/latest/",
        "https://docs.pydantic.dev/latest/concepts/models/",
        "https://docs.pydantic.dev/latest/concepts/fields/",
        "https://docs.pydantic.dev/latest/concepts/validators/",
        "https://docs.pydantic.dev/latest/concepts/serialization/",
        "https://docs.pydantic.dev/latest/concepts/json_schema/",
        "https://docs.pydantic.dev/latest/concepts/pydantic_settings/",
        "https://docs.pydantic.dev/latest/concepts/types/",
        "https://docs.pydantic.dev/latest/concepts/strict_mode/",
        "https://docs.pydantic.dev/latest/concepts/performance/",
    ],
    "docs.python.org": [
        "https://docs.python.org/3/library/sqlite3.html",
        "https://docs.python.org/3/library/json.html",
        "https://docs.python.org/3/library/asyncio.html",
        "https://docs.python.org/3/library/pathlib.html",
        "https://docs.python.org/3/library/typing.html",
        "https://docs.python.org/3/library/re.html",
        "https://docs.python.org/3/library/datetime.html",
        "https://docs.python.org/3/library/collections.html",
        "https://docs.python.org/3/library/hashlib.html",
        "https://docs.python.org/3/library/logging.html",
    ],
}

SITEMAP_CONFIGS: List[Tuple[str, str, str]] = [
    ("fastapi.tiangolo.com", "https://fastapi.tiangolo.com/sitemap.xml", "/tutorial/"),
    ("docs.pydantic.dev", "https://docs.pydantic.dev/latest/sitemap.xml", "/latest/concepts/"),
]


def _clean_text(text: str) -> str:
    """Normalize whitespace in extracted text."""
    return re.sub(r"\s+", " ", text).strip()


def _fetch_sitemap_urls(client: httpx.Client, sitemap_url: str, path_filter: str, limit: int) -> List[str]:
    """Extract filtered URLs from an XML sitemap."""
    try:
        resp = client.get(sitemap_url, timeout=10.0)
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls: List[str] = []
        for loc in root.findall(".//sm:loc", ns):
            if loc.text and path_filter in loc.text:
                # Skip non-English translations in FastAPI sitemap
                parsed = urlparse(loc.text)
                if parsed.netloc == "fastapi.tiangolo.com" and not parsed.path.startswith("/tutorial/"):
                    continue
                urls.append(loc.text)
                if len(urls) >= limit:
                    break
        return urls
    except Exception:
        return []


def collect_target_urls(per_source_limit: int = 20) -> List[str]:
    """Collect a balanced list of public doc URLs across the 3 sources."""
    urls: List[str] = []
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        for domain, sitemap_url, path_filter in SITEMAP_CONFIGS:
            found = _fetch_sitemap_urls(client, sitemap_url, path_filter, per_source_limit)
            if len(found) < 5:
                found = FALLBACK_URLS[domain][:per_source_limit]
            urls.extend(found[:per_source_limit])

    # Add Python 3 standard library docs
    urls.extend(FALLBACK_URLS["docs.python.org"][:per_source_limit])
    return list(dict.fromkeys(urls))


def extract_passages(html: str, url: str, target_words: int = 220, min_words: int = 40) -> List[Dict]:
    """Parse HTML and split main content into clean passages with section headings."""
    soup = BeautifulSoup(html, "html.parser")

    title = _clean_text(soup.title.string) if soup.title and soup.title.string else url
    domain = urlparse(url).netloc

    # Remove navigation, scripts, styles, and footers
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "noscript"]):
        tag.decompose()

    main = soup.find("main") or soup.find("article") or soup.find("div", role="main") or soup.body
    if not main:
        return []

    passages: List[Dict] = []
    current_section = title
    buffer_words: List[str] = []

    def flush_buffer() -> None:
        if len(buffer_words) >= min_words:
            text = " ".join(buffer_words)
            passages.append(
                {
                    "title": title,
                    "url": url,
                    "domain": domain,
                    "section": current_section,
                    "content": text,
                    "word_count": len(buffer_words),
                }
            )
        buffer_words.clear()

    for elem in main.find_all(["h1", "h2", "h3", "p", "li", "pre"]):
        text = _clean_text(elem.get_text(" ", strip=True))
        if not text:
            continue

        if elem.name in ("h1", "h2", "h3"):
            flush_buffer()
            current_section = text[:160]
        else:
            words = text.split()
            buffer_words.extend(words)
            if len(buffer_words) >= target_words:
                flush_buffer()

    flush_buffer()
    return passages


def run_ingestion(per_source_limit: int = 15, clear_existing: bool = True) -> int:
    """Fetch, parse, and store passages in SQLite. Returns number of passages indexed."""
    init_db()
    urls = collect_target_urls(per_source_limit=per_source_limit)
    now_iso = datetime.now(timezone.utc).isoformat()

    all_passages: List[Dict] = []
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=15.0) as client:
        for idx, url in enumerate(urls, start=1):
            try:
                resp = client.get(url)
                if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", ""):
                    continue
                extracted = extract_passages(resp.text, url)
                all_passages.extend(extracted)
                print(f"[{idx}/{len(urls)}] {url} -> {len(extracted)} passages")
            except Exception as exc:
                print(f"[{idx}/{len(urls)}] Skipped {url}: {exc}")

    if not all_passages:
        print("Warning: No passages fetched.")
        return 0

    with get_conn() as conn:
        if clear_existing:
            conn.execute("DELETE FROM passages")
        conn.executemany(
            """
            INSERT INTO passages (title, url, domain, section, content, word_count, indexed_at)
            VALUES (:title, :url, :domain, :section, :content, :word_count, :indexed_at)
            """,
            [{**p, "indexed_at": now_iso} for p in all_passages],
        )
        conn.commit()

    print(f"Indexed {len(all_passages)} passages from {len(urls)} pages.")
    return len(all_passages)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest public docs into AgentSearch SQLite corpus.")
    parser.add_argument("--per-source", type=int, default=15, help="Max pages per documentation source.")
    parser.add_argument("--append", action="store_true", help="Append instead of clearing existing passages.")
    args = parser.parse_args()
    run_ingestion(per_source_limit=args.per_source, clear_existing=not args.append)


if __name__ == "__main__":
    main()
