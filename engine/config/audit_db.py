"""SQLite structured audit and event log store with verbosity filtering."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import threading
from typing import Any

from engine.models import utc_now_iso

LEVEL_ORDER: dict[str, int] = {
    "TRACE": 10,
    "DEBUG": 20,
    "INFO": 30,
    "WARN": 40,
    "WARNING": 40,
    "ERROR": 50,
}


class AuditLogDB:
    """Thread-safe SQLite logger for engine events, config mutations, and diagnostics."""

    def __init__(self, data_dir: Path) -> None:
        self._db_path = data_dir / "audit.db"
        self._lock = threading.RLock()
        self._min_level = "INFO"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS logs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts TEXT NOT NULL,
                        level TEXT NOT NULL,
                        category TEXT NOT NULL,
                        message TEXT NOT NULL,
                        details_json TEXT NOT NULL DEFAULT '{}'
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_ts ON logs(ts DESC)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_level ON logs(level)")
                conn.commit()

    def set_verbosity(self, level: str) -> None:
        norm = (level or "INFO").upper()
        if norm in LEVEL_ORDER:
            self._min_level = norm

    def log(
        self,
        level: str,
        category: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        norm = (level or "INFO").upper()
        if norm == "WARNING":
            norm = "WARN"
        if LEVEL_ORDER.get(norm, 30) < LEVEL_ORDER.get(self._min_level, 30):
            return
        safe_details = _sanitize_for_log(details or {})
        with self._lock:
            try:
                with self._connect() as conn:
                    conn.execute(
                        "INSERT INTO logs (ts, level, category, message, details_json) VALUES (?, ?, ?, ?, ?)",
                        (
                            utc_now_iso(),
                            norm,
                            category,
                            message,
                            json.dumps(safe_details, ensure_ascii=False),
                        ),
                    )
                    conn.commit()
            except Exception:
                pass

    def query(
        self,
        limit: int = 100,
        min_level: str | None = None,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(1000, int(limit)))
        allowed_levels: list[str] | None = None
        if min_level:
            threshold = LEVEL_ORDER.get(min_level.upper(), 30)
            allowed_levels = [k for k, v in LEVEL_ORDER.items() if v >= threshold and k != "WARNING"]

        clauses: list[str] = []
        params: list[Any] = []
        if allowed_levels:
            placeholders = ",".join("?" for _ in allowed_levels)
            clauses.append(f"level IN ({placeholders})")
            params.extend(allowed_levels)
        if category:
            clauses.append("category = ?")
            params.append(category)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT id, ts, level, category, message, details_json FROM logs {where_sql} ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(sql, params).fetchall()

        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                det = json.loads(r["details_json"])
            except Exception:
                det = {}
            out.append(
                {
                    "id": int(r["id"]),
                    "ts": r["ts"],
                    "level": r["level"],
                    "category": r["category"],
                    "message": r["message"],
                    "details": det,
                }
            )
        return out


def _sanitize_for_log(obj: Any) -> Any:
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(sec in kl for sec in ("password", "token", "secret", "dpapi")):
                cleaned[k] = "***REDACTED***"
            else:
                cleaned[k] = _sanitize_for_log(v)
        return cleaned
    if isinstance(obj, list):
        return [_sanitize_for_log(x) for x in obj]
    return obj
