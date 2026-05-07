# backend/db_utils.py
import os
import sqlite3
from contextlib import contextmanager
from typing import Optional

DB_PATH = os.path.join(os.path.dirname(__file__), "file_integrity.db")

@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.commit()
        conn.close()

def init_db():
    # run the SQL in init_db.py (or call that file)
    from . import init_db as _init
    _init.init_db()

# Baseline functions
def upsert_baseline(file_path: str, file_hash: str, last_seen: str = None, criticality_score: float = 0):
    with get_conn() as con:
        con.execute(
            """INSERT INTO file_baseline(file_path, hash, last_seen, is_deleted, criticality_score)
               VALUES (?, ?, ?, 0, ?)
               ON CONFLICT(file_path) DO UPDATE SET
                 hash=excluded.hash,
                 last_seen=excluded.last_seen,
                 is_deleted=0,
                 criticality_score=excluded.criticality_score
            """,
            (file_path, file_hash or "", last_seen, criticality_score)
        )

def get_baseline(file_path: str):
    with get_conn() as con:
        cur = con.execute("SELECT hash, criticality_score FROM file_baseline WHERE file_path=? AND is_deleted=0", (file_path,))
        row = cur.fetchone()
        return dict(row) if row else None

def get_baseline_hash(file_path: str):
    res = get_baseline(file_path)
    return res["hash"] if res else None

def mark_deleted(file_path: str, when: str = None):
    with get_conn() as con:
        con.execute("UPDATE file_baseline SET is_deleted=1, last_seen=? WHERE file_path=?", (when, file_path))

def rename_baseline_path(old_path: str, new_path: str, last_seen: str = None):
    with get_conn() as con:
        cur = con.execute("SELECT hash FROM file_baseline WHERE file_path=?", (old_path,))
        row = cur.fetchone()
        if row:
            hash_val = row["hash"]
            con.execute("DELETE FROM file_baseline WHERE file_path=?", (old_path,))
            con.execute(
                """INSERT INTO file_baseline(file_path, hash, last_seen, is_deleted)
                   VALUES (?, ?, ?, 0)
                   ON CONFLICT(file_path) DO UPDATE SET
                     hash=excluded.hash,
                     last_seen=excluded.last_seen,
                     is_deleted=0
                """, (new_path, hash_val, last_seen)
            )

# Log functions
def insert_log(event_type: str, file_path: str, old_hash: str = None, new_hash: str = None, old_path: str = None, new_path: str = None, classification: str = 'Benign'):
    with get_conn() as con:
        cur = con.execute(
            "INSERT INTO logs(event_type, file_path, old_hash, new_hash, old_path, new_path, classification) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (event_type, file_path, old_hash, new_hash, old_path, new_path, classification)
        )
        return cur.lastrowid

def fetch_recent(limit: int = 100):
    with get_conn() as con:
        rows = con.execute("SELECT * FROM logs ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

def fetch_logs(q: str = None, event_type: str = None, limit: int = 200, offset: int = 0):
    sql = "SELECT * FROM logs WHERE 1=1"
    params = []
    if q:
        sql += " AND file_path LIKE ?"
        params.append(f"%{q}%")
    if event_type:
        sql += " AND event_type=?"
        params.append(event_type)
    sql += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with get_conn() as con:
        rows = con.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

def file_history(file_path: str, limit: int = 200):
    with get_conn() as con:
        rows = con.execute("SELECT * FROM logs WHERE file_path=? ORDER BY timestamp DESC LIMIT ?", (file_path, limit)).fetchall()
        return [dict(r) for r in rows]

# Alerts
def insert_alert(level: str, message: str, file_path: str = None, event_id: Optional[int] = None):
    with get_conn() as con:
        cur = con.execute("INSERT INTO alerts(level, message, file_path, event_id) VALUES (?, ?, ?, ?)", (level, message, file_path, event_id))
        return cur.lastrowid

def fetch_alerts(limit: int = 100):
    with get_conn() as con:
        rows = con.execute("SELECT * FROM alerts ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

def get_stats():
    with get_conn() as con:
        # Get count per event type
        event_counts = con.execute("SELECT event_type, COUNT(*) as count FROM logs GROUP BY event_type").fetchall()
        stats = {r["event_type"]: r["count"] for r in event_counts}
        
        # Get total files monitored
        total_files = con.execute("SELECT COUNT(*) as count FROM file_baseline WHERE is_deleted=0").fetchone()["count"]
        stats["total_files"] = total_files
        
        # Get total alerts
        total_alerts = con.execute("SELECT COUNT(*) as count FROM alerts").fetchone()["count"]
        stats["total_alerts"] = total_alerts
        
        return stats
