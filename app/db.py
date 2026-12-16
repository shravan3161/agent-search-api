"""SQLite database initialization and helper functions."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import DB_PATH


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS passages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    domain TEXT NOT NULL,
    section TEXT,
    content TEXT NOT NULL,
    word_count INTEGER NOT NULL,
    indexed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_passages_domain ON passages(domain);
CREATE INDEX IF NOT EXISTS idx_passages_url ON passages(url);

-- FTS5 virtual table for fast BM25 keyword search
CREATE VIRTUAL TABLE IF NOT EXISTS passages_fts USING fts5(
    title,
    section,
    content,
    content='passages',
    content_rowid='id',
    tokenize='porter unicode61'
);

-- Keep FTS5 in sync with passages table
CREATE TRIGGER IF NOT EXISTS passages_ai AFTER INSERT ON passages BEGIN
    INSERT INTO passages_fts(rowid, title, section, content)
    VALUES (new.id, new.title, new.section, new.content);
END;

CREATE TRIGGER IF NOT EXISTS passages_ad AFTER DELETE ON passages BEGIN
    INSERT INTO passages_fts(passages_fts, rowid, title, section, content)
    VALUES ('delete', old.id, old.title, old.section, old.content);
END;

CREATE TRIGGER IF NOT EXISTS passages_au AFTER UPDATE ON passages BEGIN
    INSERT INTO passages_fts(passages_fts, rowid, title, section, content)
    VALUES ('delete', old.id, old.title, old.section, old.content);
    INSERT INTO passages_fts(rowid, title, section, content)
    VALUES (new.id, new.title, new.section, new.content);
END;

-- API Keys table
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    key_prefix TEXT NOT NULL,
    rate_limit_per_min INTEGER NOT NULL DEFAULT 30,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

-- Usage & rate-limit logs
CREATE TABLE IF NOT EXISTS usage_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_id INTEGER,
    endpoint TEXT NOT NULL,
    query TEXT,
    mode TEXT,
    status_code INTEGER NOT NULL,
    latency_ms REAL NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (key_id) REFERENCES api_keys(id)
);

CREATE INDEX IF NOT EXISTS idx_usage_key_time ON usage_logs(key_id, created_at);
"""


def init_db(db_path: Path = DB_PATH) -> None:
    """Create tables, FTS5 virtual table, and indexes if they do not exist."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


@contextmanager
def get_conn(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row_factory set to sqlite3.Row."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
