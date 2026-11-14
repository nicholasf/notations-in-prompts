"""Hashes that identify a context: of its request body, and of the database behind it."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path


def body_sha256(body: object) -> str:
    """SHA-256 of a request body as canonical JSON (sorted keys), so key order does not matter."""
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def database_sha256(path: Path) -> str:
    """SHA-256 of a database's SQL dump: independent of the SQLite library's file format details."""
    con = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    try:
        return hashlib.sha256('\n'.join(con.iterdump()).encode()).hexdigest()
    finally:
        con.close()
