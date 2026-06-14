#!/usr/bin/env python3
"""SQLite database for pipeline state tracking.

Table: states
  state_code     TEXT PK    — nj, tx, etc.
  state_name     TEXT       — New Jersey
  status         TEXT       — pending → scraping_cities → enriching → imported → archived → done
  started_at     TEXT       — ISO timestamp
  finished_at    TEXT       — ISO timestamp
  total_officers INTEGER
  with_email     INTEGER
  with_office    INTEGER
  with_mobile    INTEGER
  clean_json_path TEXT      — path to final clean JSON
  archive_path   TEXT       — path to archived raw files
  last_token_index INTEGER  — reserved (unused)
"""

import os
import sqlite3

DB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(DB_DIR, 'pipeline.db')


def _conn():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = _conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS states (
            state_code       TEXT PRIMARY KEY,
            state_name       TEXT NOT NULL,
            status           TEXT NOT NULL DEFAULT 'pending',
            started_at       TEXT,
            finished_at      TEXT,
            total_officers   INTEGER DEFAULT 0,
            with_email       INTEGER DEFAULT 0,
            with_office      INTEGER DEFAULT 0,
            with_mobile      INTEGER DEFAULT 0,
            clean_json_path  TEXT,
            archive_path     TEXT,
            last_token_index INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


def get_state(state_code):
    conn = _conn()
    columns = [d[1] for d in conn.execute("PRAGMA table_info(states)").fetchall()]
    row = conn.execute("SELECT * FROM states WHERE state_code = ?", (state_code,)).fetchone()
    conn.close()
    if not row:
        return None
    return dict(zip(columns, row))


def upsert_state(state_code, **kwargs):
    conn = _conn()
    if kwargs:
        set_clause = ", ".join(f"{c} = ?" for c in kwargs)
        values = list(kwargs.values())
        conn.execute(f"UPDATE states SET {set_clause} WHERE state_code = ?", values + [state_code])
        if conn.execute("SELECT changes()").fetchone()[0] == 0:
            cols = ['state_code'] + list(kwargs.keys())
            placeholders = ['?'] + ['?'] * len(kwargs)
            conn.execute(
                f"INSERT INTO states ({', '.join(cols)}) VALUES ({', '.join(placeholders)})",
                [state_code] + values
            )
    conn.commit()
    conn.close()


def get_pending_states():
    conn = _conn()
    rows = conn.execute(
        "SELECT state_code, state_name, status FROM states WHERE status != 'done' ORDER BY state_code"
    ).fetchall()
    conn.close()
    return [{"code": r[0], "name": r[1], "status": r[2]} for r in rows]


def get_all_states():
    conn = _conn()
    rows = conn.execute(
        "SELECT state_code, state_name, status FROM states ORDER BY state_code"
    ).fetchall()
    conn.close()
    return [{"code": r[0], "name": r[1], "status": r[2]} for r in rows]
