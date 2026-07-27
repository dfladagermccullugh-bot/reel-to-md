from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS reels (
  id INTEGER PRIMARY KEY,
  file_hash TEXT UNIQUE NOT NULL,
  source_id TEXT,
  source_url TEXT,
  creator TEXT,
  original_file TEXT NOT NULL,
  markdown_file TEXT,
  status TEXT NOT NULL,
  processed_at TEXT,
  error TEXT
);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    _ensure_column(conn, "reels", "source_id", "TEXT")
    conn.commit()
    return conn


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def find_by_hash(conn: sqlite3.Connection, file_hash: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM reels WHERE file_hash = ?", (file_hash,)).fetchone()


def find_processed_by_source(conn: sqlite3.Connection, source_url: str | None, source_id: str | None) -> sqlite3.Row | None:
    if source_id:
        row = conn.execute(
            "SELECT * FROM reels WHERE source_id = ? AND status = 'processed' ORDER BY id DESC LIMIT 1",
            (source_id,),
        ).fetchone()
        if row:
            return row
    if source_url:
        return conn.execute(
            "SELECT * FROM reels WHERE source_url = ? AND status = 'processed' ORDER BY id DESC LIMIT 1",
            (source_url,),
        ).fetchone()
    return None


def create_pending(
    conn: sqlite3.Connection,
    file_hash: str,
    original_file: str,
    source_url: str | None,
    creator: str | None,
    source_id: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO reels
        (file_hash, source_id, source_url, creator, original_file, status)
        VALUES (?, ?, ?, ?, ?, 'pending')
        """,
        (file_hash, source_id, source_url, creator, original_file),
    )
    conn.commit()


def update_status(
    conn: sqlite3.Connection,
    file_hash: str,
    status: str,
    markdown_file: str | None = None,
    error: str | None = None,
) -> None:
    processed_at = datetime.now(timezone.utc).isoformat(timespec="seconds") if status == "processed" else None
    conn.execute(
        """
        UPDATE reels
        SET status = ?,
            markdown_file = COALESCE(?, markdown_file),
            processed_at = COALESCE(?, processed_at),
            error = ?
        WHERE file_hash = ?
        """,
        (status, markdown_file, processed_at, error, file_hash),
    )
    conn.commit()


def record_url_failure(conn: sqlite3.Connection, url: str, error: str, source_id: str | None = None) -> str:
    file_hash = "url:" + sha256_text(url)
    create_pending(conn, file_hash, url, url, None, source_id=source_id)
    update_status(conn, file_hash, "failed", error=error)
    return file_hash


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
