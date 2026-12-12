"""Tầng dữ liệu: SQLite (không cần cài DB server, phù hợp demo & thiết bị biên)."""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    department TEXT DEFAULT '',
    position TEXT DEFAULT '',
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    active INTEGER DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS face_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    vector BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
    ts TEXT NOT NULL,
    day TEXT NOT NULL,
    kind TEXT NOT NULL,          -- IN | OUT
    status TEXT NOT NULL,        -- ON_TIME | LATE | EARLY_LEAVE | NORMAL_OUT
    minutes_off INTEGER DEFAULT 0,
    device_id TEXT DEFAULT '',
    score REAL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_att_day ON attendance(day);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    name TEXT DEFAULT '',
    last_seen TEXT,
    frames INTEGER DEFAULT 0
);
"""

EMP_FIELDS = ("code", "name", "department", "position", "email", "phone", "active")


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


class Database:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        self._lock = threading.Lock()

    def _q(self, sql, params=()):
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    # ---------- nhân viên ----------
    def create_employee(self, data: dict) -> dict:
        vals = {k: data.get(k, "" if k != "active" else 1) for k in EMP_FIELDS}
        cur = self._q(
            "INSERT INTO employees(code,name,department,position,email,phone,active,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (*[vals[k] for k in EMP_FIELDS], now_iso()))
        return self.get_employee(cur.lastrowid)

    def get_employee(self, emp_id: int) -> dict | None:
        r = self._q(
            "SELECT e.*, (SELECT COUNT(*) FROM face_embeddings f WHERE f.employee_id=e.id) AS faces "
            "FROM employees e WHERE e.id=?", (emp_id,)).fetchone()
        return dict(r) if r else None

    def get_employee_by_code(self, code: str) -> dict | None:
        r = self._q("SELECT id FROM employees WHERE code=?", (code,)).fetchone()
        return self.get_employee(r["id"]) if r else None

    def list_employees(self, q: str = "") -> list[dict]:
        like = f"%{q}%"
        rows = self._q(
            "SELECT e.*, (SELECT COUNT(*) FROM face_embeddings f WHERE f.employee_id=e.id) AS faces "
            "FROM employees e WHERE e.name LIKE ? OR e.code LIKE ? OR e.department LIKE ? ORDER BY e.id",
            (like, like, like)).fetchall()
        return [dict(r) for r in rows]

    def update_employee(self, emp_id: int, data: dict) -> dict | None:
        sets = [(k, data[k]) for k in EMP_FIELDS if k in data and data[k] is not None]
        if sets:
            self._q(f"UPDATE employees SET {', '.join(k + '=?' for k, _ in sets)} WHERE id=?",
                    (*[v for _, v in sets], emp_id))
        return self.get_employee(emp_id)

    def delete_employee(self, emp_id: int) -> bool:
        return self._q("DELETE FROM employees WHERE id=?", (emp_id,)).rowcount > 0

    # ---------- khuôn mặt ----------
    def add_embedding(self, emp_id: int, vec: np.ndarray) -> int:
        blob = np.asarray(vec, dtype=np.float32).tobytes()
        return self._q("INSERT INTO face_embeddings(employee_id,vector,created_at) VALUES (?,?,?)",
                       (emp_id, blob, now_iso())).lastrowid

    def clear_embeddings(self, emp_id: int) -> int:
        return self._q("DELETE FROM face_embeddings WHERE employee_id=?", (emp_id,)).rowcount

    def all_embeddings(self) -> list[tuple[int, np.ndarray]]:
        rows = self._q("SELECT f.employee_id, f.vector FROM face_embeddings f "
                       "JOIN employees e ON e.id=f.employee_id WHERE e.active=1").fetchall()
        return [(r["employee_id"], np.frombuffer(r["vector"], dtype=np.float32)) for r in rows]

    # ---------- chấm công ----------
    def add_attendance(self, rec: dict) -> dict:
        cur = self._q(
            "INSERT INTO attendance(employee_id,ts,day,kind,status,minutes_off,device_id,score) VALUES (?,?,?,?,?,?,?,?)",
            (rec["employee_id"], rec["ts"], rec["day"], rec["kind"], rec["status"],
             rec.get("minutes_off", 0), rec.get("device_id", ""), rec.get("score", 0.0)))
        return self.get_attendance(cur.lastrowid)

    def get_attendance(self, att_id: int) -> dict | None:
        r = self._q("SELECT a.*, e.name, e.code, e.department FROM attendance a JOIN employees e ON e.id=a.employee_id "
                    "WHERE a.id=?", (att_id,)).fetchone()
        return dict(r) if r else None

    def last_attendance(self, emp_id: int, day: str | None = None) -> dict | None:
        if day:
            r = self._q("SELECT * FROM attendance WHERE employee_id=? AND day=? ORDER BY ts DESC, id DESC LIMIT 1",
                        (emp_id, day)).fetchone()
        else:
            r = self._q("SELECT * FROM attendance WHERE employee_id=? ORDER BY ts DESC, id DESC LIMIT 1",
                        (emp_id,)).fetchone()
        return dict(r) if r else None

    def list_attendance(self, day_from: str | None = None, day_to: str | None = None,
                        employee_id: int | None = None, limit: int = 500) -> list[dict]:
        sql = ("SELECT a.*, e.name, e.code, e.department FROM attendance a "
               "JOIN employees e ON e.id=a.employee_id WHERE 1=1")
        p: list = []
        if day_from:
            sql += " AND a.day>=?"; p.append(day_from)
        if day_to:
            sql += " AND a.day<=?"; p.append(day_to)
        if employee_id:
            sql += " AND a.employee_id=?"; p.append(employee_id)
        sql += " ORDER BY a.ts DESC, a.id DESC LIMIT ?"; p.append(limit)
        return [dict(r) for r in self._q(sql, p).fetchall()]

    # ---------- thiết bị ----------
    def touch_device(self, dev_id: str, name: str = "") -> None:
        self._q("INSERT INTO devices(id,name,last_seen,frames) VALUES (?,?,?,1) "
                "ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen, frames=frames+1",
                (dev_id, name or dev_id, now_iso()))

    def list_devices(self) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM devices ORDER BY id").fetchall()]
