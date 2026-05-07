# backend/init_db.py
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "file_integrity.db")

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Basic schema: baseline (current hash), logs (audit trail), alerts
    c.executescript("""
    PRAGMA journal_mode = WAL;

    CREATE TABLE IF NOT EXISTS file_baseline (
        file_path TEXT PRIMARY KEY,
        hash TEXT,
        last_seen DATETIME,
        is_deleted INTEGER DEFAULT 0,
        criticality_score REAL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT NOT NULL,    -- Create / Modify / Delete / Rename / Event Loss Recovery
        file_path TEXT NOT NULL,
        old_hash TEXT,
        new_hash TEXT,
        old_path TEXT,
        new_path TEXT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        classification TEXT DEFAULT 'Benign'
    );

    CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        level TEXT,
        message TEXT,
        file_path TEXT,
        event_id INTEGER,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    );
    """)

    conn.commit()
    conn.close()
    print("✅ Initialized DB at:", DB_PATH)

if __name__ == "__main__":
    init_db()
