#!/usr/bin/env python3
"""Initialize states.db and consolidate clean JSONs into tmp/."""

import json
import os
import shutil
import sqlite3
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
TMP = os.path.join(BASE, 'tmp')
ARCHIVE_SRC = os.path.join(
    BASE, '..', '_archive',
    'custom_RATE_MLOs_scrapper_20260601_035019', 'tmp'
)
DB_PATH = os.path.join(BASE, 'states.db')
OLD_DB = os.path.join(BASE, 'pipeline.db')

STATE_NAMES = {
    "ak": "Alaska", "al": "Alabama", "az": "Arizona", "ca": "California",
    "fl": "Florida", "hi": "Hawaii", "il": "Illinois", "nj": "New Jersey",
    "nv": "Nevada", "tx": "Texas", "wa": "Washington",
}


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scraped_states (
            state_code     TEXT PRIMARY KEY,
            state_name     TEXT NOT NULL,
            total_officers INTEGER DEFAULT 0,
            clean_json     TEXT,
            sheet_tab      TEXT,
            sheet_gid      TEXT,
            imported_at    TEXT,
            notes          TEXT
        )
    """)
    conn.commit()
    conn.close()
    print(f"  Created: {DB_PATH}")


def get_officer_count(path):
    try:
        data = json.load(open(path))
        return len(data) if isinstance(data, list) else 0
    except Exception:
        return 0


def consolidate_clean_jsons():
    """Copy clean JSONs from old archive into tmp/, skip if already present."""
    os.makedirs(TMP, exist_ok=True)
    moved = []

    # Walk old archive for clean files
    for root, dirs, files in os.walk(ARCHIVE_SRC):
        for f in files:
            if 'loan_officers_clean' in f and not f.endswith('_pre_retry.json'):
                src = os.path.join(root, f)
                dst = os.path.join(TMP, f)
                if not os.path.exists(dst):
                    shutil.copy2(src, dst)
                    moved.append(f)
                    print(f"  + Copied: {f} ({get_officer_count(dst)} officers)")
                else:
                    print(f"  = Already exists: {f}")

    return moved


def seed_db():
    conn = sqlite3.connect(DB_PATH)
    now = datetime.now().isoformat()

    states_data = [
        # (code, name, clean_filename)
        ('il', 'Illinois',   'il_loan_officers_clean.json'),
        ('nv', 'Nevada',     'nv_loan_officers_clean.json'),
        ('ak', 'Alaska',     'ak_loan_officers_clean.json'),
        ('az', 'Arizona',    'az_loan_officers_clean.json'),
        ('fl', 'Florida',    'fl_loan_officers_clean.json'),
        ('nj', 'New Jersey', 'nj_loan_officers_clean.json'),
        ('tx', 'Texas',      'tx_loan_officers_clean.json'),
        ('wa', 'Washington', 'wa_loan_officers_clean.json'),
    ]

    for code, name, fname in states_data:
        path = os.path.join(TMP, fname) if fname else None
        count = get_officer_count(path) if path and os.path.exists(path) else 0

        conn.execute("""
            INSERT OR REPLACE INTO scraped_states
                (state_code, state_name, total_officers, clean_json, imported_at, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            code, name, count,
            path if path and os.path.exists(path) else None,
            now if count > 0 else None,
            'clean JSON missing' if not (path and os.path.exists(path)) else None
        ))

    # States in old DB but no clean JSON file found
    for code, name, count in [('al', 'Alabama', 6), ('ca', 'California', 168), ('hi', 'Hawaii', 16)]:
        conn.execute("""
            INSERT OR REPLACE INTO scraped_states
                (state_code, state_name, total_officers, clean_json, imported_at, notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (code, name, count, None, now, 'clean JSON lost during archive migration'))

    conn.commit()
    conn.close()
    print("  Seeded scraped_states table")


def show_status():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT state_code, state_name, total_officers, clean_json, notes "
        "FROM scraped_states ORDER BY state_code"
    ).fetchall()
    conn.close()

    print(f"\n{'Code':4s} {'State':20s} {'Officers':>8s}  {'Clean JSON':>6s}  {'Notes':30s}")
    print('-' * 80)
    for code, name, count, clean_json, notes in rows:
        has_json = '✓' if clean_json else '✗'
        n = notes or ''
        print(f"{code:4s} {name:20s} {count:>8d}  {has_json:>6s}  {n:30s}")
    print()


if __name__ == '__main__':
    print("=== Setting up states.db ===")
    init_db()
    print("\n=== Consolidating clean JSONs ===")
    consolidate_clean_jsons()
    print("\n=== Seeding database ===")
    seed_db()
    print("\n=== Final Status ===")
    show_status()
