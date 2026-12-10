"""Translation memory of human-approved translations.

Only translations a person approved are stored. An exact match (same language
pair, same text after whitespace/Unicode normalization) is reused without a
model call; close matches are shown to the reviewer and given to the model as
a reference for consistent wording. The database lives in
``data/translation_memory/`` and is never committed.
"""
from difflib import SequenceMatcher
from pathlib import Path
import re
import sqlite3
from threading import Lock
from time import time
import unicodedata

SCHEMA = """
CREATE TABLE IF NOT EXISTS units (
    id INTEGER PRIMARY KEY,
    source_language TEXT NOT NULL,
    target_language TEXT NOT NULL,
    source_key TEXT NOT NULL,
    source_text TEXT NOT NULL,
    target_text TEXT NOT NULL,
    origin TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL,
    use_count INTEGER NOT NULL DEFAULT 0,
    UNIQUE (source_language, target_language, source_key)
);
"""
FUZZY_THRESHOLD = 0.75
MAX_TEXT = 20000


def memory_key(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


class TranslationMemory:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = Lock()
        self._ready = False

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        if not self._ready:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection.executescript(SCHEMA)
            self._ready = True
        return connection

    def add(self, source_language: str, target_language: str, source_text: str, target_text: str,
            origin: str) -> None:
        key = memory_key(source_text)
        if not key or not target_text.strip() or len(source_text) > MAX_TEXT or len(target_text) > MAX_TEXT:
            raise ValueError("Translation memory needs a non-empty source and translation.")
        now = time()
        with self._lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO units (source_language, target_language, source_key, source_text, target_text, origin, created, updated)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (source_language, target_language, source_key) DO UPDATE SET"
                " target_text = excluded.target_text, source_text = excluded.source_text,"
                " origin = excluded.origin, updated = excluded.updated",
                (str(source_language), str(target_language), key, source_text, target_text, origin, now, now))

    def exact(self, source_language: str, target_language: str, source_text: str) -> dict | None:
        if not self.path.is_file():
            return None
        key = memory_key(source_text)
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM units WHERE source_language = ? AND target_language = ? AND source_key = ?",
                (str(source_language), str(target_language), key)).fetchone()
            if row is None:
                return None
            connection.execute("UPDATE units SET use_count = use_count + 1 WHERE id = ?", (row["id"],))
            return {**dict(row), "score": 1.0}

    def similar(self, source_language: str, target_language: str, source_text: str, limit: int = 2) -> list[dict]:
        key = memory_key(source_text)
        if not key or not self.path.is_file():
            return []
        low, high = int(len(key) * 0.6), int(len(key) / 0.6) + 1
        with self._lock, self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM units WHERE source_language = ? AND target_language = ?"
                " AND length(source_key) BETWEEN ? AND ? AND source_key != ?",
                (str(source_language), str(target_language), low, high, key)).fetchall()
        scored = []
        for row in rows:
            matcher = SequenceMatcher(None, key, row["source_key"], autojunk=False)
            if matcher.real_quick_ratio() < FUZZY_THRESHOLD or matcher.quick_ratio() < FUZZY_THRESHOLD:
                continue
            score = matcher.ratio()
            if score >= FUZZY_THRESHOLD:
                scored.append({**dict(row), "score": round(score, 3)})
        scored.sort(key=lambda item: -item["score"])
        return scored[:limit]

    def entries(self, limit: int = 500) -> list[dict]:
        if not self.path.is_file():
            return []
        with self._lock, self._connect() as connection:
            rows = connection.execute("SELECT * FROM units ORDER BY updated DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def delete(self, entry_id: int) -> None:
        with self._lock, self._connect() as connection:
            connection.execute("DELETE FROM units WHERE id = ?", (entry_id,))

    def count(self) -> int:
        if not self.path.is_file():
            return 0
        with self._lock, self._connect() as connection:
            return connection.execute("SELECT COUNT(*) FROM units").fetchone()[0]


def memory_instruction(matches: list[dict]) -> str:
    if not matches:
        return ""
    examples = "\n".join(f"Source: {m['source_text']}\nApproved translation: {m['target_text']}" for m in matches)
    return ("Approved translations of similar requirements (reference only; keep their terminology and "
            "phrasing where the meaning is the same, but translate the new source exactly):\n" + examples)
