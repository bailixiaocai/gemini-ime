"""Persistent user memory store for predictive auto-complete and personal pinyin frequency."""

import json
import math
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Optional

from pypinyin import Style, pinyin

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
URL_RE = re.compile(
    r"^(?:https?://|www\.)\S+$|^[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.(?:com|cn|net|org|io|ai|dev|edu|gov|co|me|app|xyz)(?:/\S*)?$",
    re.IGNORECASE,
)
PURE_DIGITS_RE = re.compile(r"^\d+$")
CN_ONLY_RE = re.compile(r"^[\u4e00-\u9fff]+$")
ALPHA_RE = re.compile(r"[^a-z]")


@dataclass
class MemoryEntry:
    id: int
    text: str
    kind: str
    py_joined: str
    initials: str
    freq: int
    pinned: bool
    last_used_ts: float
    created_ts: float


def classify_text(text: str) -> str:
    t = text.strip()
    if EMAIL_RE.match(t):
        return "email"
    if URL_RE.match(t):
        return "url"
    if CN_ONLY_RE.match(t):
        return "chinese"
    if any("\u4e00" <= ch <= "\u9fff" for ch in t):
        return "chinese"
    return "english"


def _compute_pinyin_keys(text: str) -> tuple[str, str]:
    """Compute (py_joined, initials) for Chinese text or ASCII lowercase prefix keys."""
    if any("\u4e00" <= ch <= "\u9fff" for ch in text):
        res = pinyin(text, style=Style.NORMAL, heteronym=False, v_to_u=False, errors="ignore")
        syllables = []
        for item in res:
            if item:
                s = ALPHA_RE.sub("", item[0].lower().replace("ü", "v"))
                if s:
                    syllables.append(s)
        py_joined = "".join(syllables)
        initials = "".join(s[0] for s in syllables if s)
        return py_joined, initials
    clean = ALPHA_RE.sub("", text.lower())
    return clean, clean[:1]


def _shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def should_auto_learn(text: str, heuristic_enabled: bool = True) -> bool:
    """Filter out passwords, short fragments, and pure numbers before auto-learning."""
    if not text:
        return False
    if "\n" in text or "\r" in text or "\t" in text:
        return False
    t = text.strip()
    if len(t) < 4 or len(t) > 120:
        return False
    if PURE_DIGITS_RE.match(t):
        return False

    kind = classify_text(t)
    # Emails and URLs are explicitly allowed and valuable to remember
    if kind in ("email", "url"):
        return True

    if not heuristic_enabled:
        return True

    # Reject likely random passwords: no spaces, mixed >=3 character classes, high entropy
    if " " not in t and kind == "english":
        has_lower = any("a" <= c <= "z" for c in t)
        has_upper = any("A" <= c <= "Z" for c in t)
        has_digit = any("0" <= c <= "9" for c in t)
        has_symbol = any(not c.isalnum() for c in t)
        classes = int(has_lower) + int(has_upper) + int(has_digit) + int(has_symbol)
        if classes >= 3 and len(t) >= 6:
            return False
        if classes >= 2 and has_symbol and len(t) >= 6 and _shannon_entropy(t) >= 3.2:
            return False

    return True


class MemoryStore:
    """Thread-safe SQLite storage for learned texts and personal pinyin frequencies."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode = WAL")
            cur.execute("PRAGMA synchronous = NORMAL")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS user_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL UNIQUE,
                    text_lower TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    py_joined TEXT NOT NULL DEFAULT '',
                    initials TEXT NOT NULL DEFAULT '',
                    freq INTEGER NOT NULL DEFAULT 1,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    last_used_ts REAL NOT NULL,
                    created_ts REAL NOT NULL
                )
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_mem_text_lower ON user_memory(text_lower)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_mem_py ON user_memory(py_joined)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_mem_init ON user_memory(initials)"
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS user_pinyin_freq (
                    word TEXT NOT NULL,
                    py_joined TEXT NOT NULL,
                    count INTEGER NOT NULL DEFAULT 1,
                    last_used_ts REAL NOT NULL,
                    PRIMARY KEY (word, py_joined)
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS user_phrases (
                    word TEXT NOT NULL UNIQUE,
                    py_joined TEXT NOT NULL,
                    initials TEXT NOT NULL,
                    count INTEGER NOT NULL DEFAULT 1,
                    last_used_ts REAL NOT NULL
                )
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_uphrase_init ON user_phrases(initials, count DESC)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_uphrase_py ON user_phrases(py_joined, count DESC)"
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    def record_text(
        self,
        text: str,
        kind: Optional[str] = None,
        bypass_filter: bool = False,
        heuristic_enabled: bool = True,
        pinned: bool = False,
    ) -> bool:
        t = text.strip()
        if not t:
            return False
        if not bypass_filter and not should_auto_learn(t, heuristic_enabled=heuristic_enabled):
            return False

        now = time.time()
        resolved_kind = kind or classify_text(t)
        py_joined, initials = _compute_pinyin_keys(t)
        t_lower = t.lower()

        with self._lock:
            cur = self._conn.cursor()
            existing = cur.execute(
                "SELECT id, freq, pinned FROM user_memory WHERE text = ?", (t,)
            ).fetchone()
            if existing:
                new_pinned = 1 if (existing["pinned"] or pinned) else 0
                cur.execute(
                    """
                    UPDATE user_memory
                    SET freq = freq + 1, last_used_ts = ?, pinned = ?,
                        kind = COALESCE(?, kind)
                    WHERE id = ?
                    """,
                    (now, new_pinned, kind, existing["id"]),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO user_memory
                    (text, text_lower, kind, py_joined, initials, freq, pinned, last_used_ts, created_ts)
                    VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (t, t_lower, resolved_kind, py_joined, initials, 1 if pinned else 0, now, now),
                )
            self._conn.commit()
        return True

    def boost_memory(self, text: str) -> None:
        t = text.strip()
        if not t:
            return
        now = time.time()
        with self._lock:
            self._conn.execute(
                "UPDATE user_memory SET freq = freq + 1, last_used_ts = ? WHERE text = ?",
                (now, t),
            )
            self._conn.commit()

    def forget_text(self, text: str) -> bool:
        t = text.strip()
        if not t:
            return False
        with self._lock:
            cur = self._conn.execute("DELETE FROM user_memory WHERE text = ?", (t,))
            self._conn.commit()
            return cur.rowcount > 0

    def set_pinned(self, text: str, pinned: bool) -> bool:
        t = text.strip()
        with self._lock:
            cur = self._conn.execute(
                "UPDATE user_memory SET pinned = ? WHERE text = ?",
                (1 if pinned else 0, t),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def add_or_update_custom(
        self, text: str, kind: str = "custom", pinned: bool = True, old_text: Optional[str] = None
    ) -> bool:
        t = text.strip()
        if not t:
            return False
        now = time.time()
        resolved_kind = kind if kind != "auto" else classify_text(t)
        py_joined, initials = _compute_pinyin_keys(t)
        with self._lock:
            cur = self._conn.cursor()
            if old_text and old_text.strip() != t:
                cur.execute("DELETE FROM user_memory WHERE text = ?", (old_text.strip(),))
            existing = cur.execute(
                "SELECT id FROM user_memory WHERE text = ?", (t,)
            ).fetchone()
            if existing:
                cur.execute(
                    """
                    UPDATE user_memory
                    SET kind = ?, pinned = ?, py_joined = ?, initials = ?, last_used_ts = ?
                    WHERE id = ?
                    """,
                    (resolved_kind, 1 if pinned else 0, py_joined, initials, now, existing["id"]),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO user_memory
                    (text, text_lower, kind, py_joined, initials, freq, pinned, last_used_ts, created_ts)
                    VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        t,
                        t.lower(),
                        resolved_kind,
                        py_joined,
                        initials,
                        1 if pinned else 0,
                        now,
                        now,
                    ),
                )
            self._conn.commit()
        return True

    def query_memory(self, prefix: str, mode: str = "cn", limit: int = 8) -> list[MemoryEntry]:
        p = prefix.strip().lower()
        if len(p) < 2:
            return []

        like_pattern = p + "%"
        with self._lock:
            cur = self._conn.cursor()
            if mode == "cn":
                rows = cur.execute(
                    """
                    SELECT * FROM user_memory
                    WHERE text_lower != ?
                      AND (text_lower LIKE ? OR py_joined LIKE ? OR initials LIKE ?)
                    ORDER BY
                        pinned DESC,
                        CASE WHEN text_lower LIKE ? THEN 1 ELSE 0 END DESC,
                        CASE WHEN kind IN ('email', 'url', 'custom') THEN 1 ELSE 0 END DESC,
                        freq DESC,
                        last_used_ts DESC
                    LIMIT ?
                    """,
                    (p, like_pattern, like_pattern, like_pattern, like_pattern, limit),
                ).fetchall()
            else:
                rows = cur.execute(
                    """
                    SELECT * FROM user_memory
                    WHERE text_lower != ?
                      AND text_lower LIKE ?
                    ORDER BY
                        pinned DESC,
                        CASE WHEN kind IN ('email', 'url', 'custom') THEN 1 ELSE 0 END DESC,
                        freq DESC,
                        last_used_ts DESC
                    LIMIT ?
                    """,
                    (p, like_pattern, limit),
                ).fetchall()

        return [
            MemoryEntry(
                id=r["id"],
                text=r["text"],
                kind=r["kind"],
                py_joined=r["py_joined"],
                initials=r["initials"],
                freq=r["freq"],
                pinned=bool(r["pinned"]),
                last_used_ts=r["last_used_ts"],
                created_ts=r["created_ts"],
            )
            for r in rows
        ]

    def list_all(self, search: str = "", kind: str = "all") -> list[MemoryEntry]:
        s = search.strip().lower()
        sql = "SELECT * FROM user_memory WHERE 1=1"
        params: list = []
        if kind and kind != "all":
            sql += " AND kind = ?"
            params.append(kind)
        if s:
            sql += " AND (text_lower LIKE ? OR py_joined LIKE ?)"
            params.extend([f"%{s}%", f"%{s}%"])
        sql += " ORDER BY pinned DESC, freq DESC, last_used_ts DESC"

        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [
            MemoryEntry(
                id=r["id"],
                text=r["text"],
                kind=r["kind"],
                py_joined=r["py_joined"],
                initials=r["initials"],
                freq=r["freq"],
                pinned=bool(r["pinned"]),
                last_used_ts=r["last_used_ts"],
                created_ts=r["created_ts"],
            )
            for r in rows
        ]

    def clear_unpinned(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM user_memory WHERE pinned = 0")
            self._conn.commit()
            return cur.rowcount

    def export_json(self, file_path: str) -> int:
        entries = self.list_all()
        payload = [
            {
                "text": e.text,
                "kind": e.kind,
                "freq": e.freq,
                "pinned": e.pinned,
                "last_used_ts": e.last_used_ts,
                "created_ts": e.created_ts,
            }
            for e in entries
        ]
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return len(payload)

    def import_json(self, file_path: str) -> int:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return 0
        count = 0
        for item in data:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            kind = str(item.get("kind", "")).strip() or classify_text(text)
            pinned = bool(item.get("pinned", False))
            if self.add_or_update_custom(text, kind=kind, pinned=pinned):
                count += 1
        return count

    def boost_pinyin_word(self, word: str, py_joined: str) -> None:
        if not word or not py_joined:
            return
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO user_pinyin_freq (word, py_joined, count, last_used_ts)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(word, py_joined) DO UPDATE SET
                    count = count + 1,
                    last_used_ts = excluded.last_used_ts
                """,
                (word, py_joined, now),
            )
            self._conn.commit()

    def get_pinyin_boosts(self, py_joined: str) -> dict[str, int]:
        if not py_joined:
            return {}
        with self._lock:
            rows = self._conn.execute(
                "SELECT word, count FROM user_pinyin_freq WHERE py_joined = ?",
                (py_joined,),
            ).fetchall()
        return {r["word"]: r["count"] for r in rows}

    def get_all_pinyin_boosts_for_words(self, words: list[str]) -> dict[tuple[str, str], int]:
        if not words:
            return {}
        placeholders = ",".join("?" for _ in words)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT word, py_joined, count FROM user_pinyin_freq WHERE word IN ({placeholders})",
                words,
            ).fetchall()
        return {(r["word"], r["py_joined"]): r["count"] for r in rows}

    def boost_user_phrase(self, word: str) -> None:
        """Remember 2-12 character Chinese phrases/sentences for fast initials & full-pinyin recall."""
        w = word.strip()
        if not (2 <= len(w) <= 12) or not CN_ONLY_RE.match(w):
            return
        py_joined, initials = _compute_pinyin_keys(w)
        if not py_joined or not initials:
            return
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO user_phrases (word, py_joined, initials, count, last_used_ts)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(word) DO UPDATE SET
                    count = count + 1,
                    last_used_ts = excluded.last_used_ts
                """,
                (w, py_joined, initials, now),
            )
            self._conn.commit()

    def query_user_phrases(self, query: str, limit: int = 6) -> list[tuple[str, str, int]]:
        q = query.strip().lower()
        if len(q) < 2:
            return []
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT word, py_joined, count FROM user_phrases
                WHERE py_joined = ? OR initials = ?
                ORDER BY
                    CASE WHEN py_joined = ? THEN 1 ELSE 0 END DESC,
                    count DESC,
                    last_used_ts DESC
                LIMIT ?
                """,
                (q, q, q, limit),
            ).fetchall()
        return [(r["word"], r["py_joined"], r["count"]) for r in rows]
