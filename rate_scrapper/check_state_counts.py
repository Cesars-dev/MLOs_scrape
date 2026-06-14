#!/usr/bin/env python3
"""Fetch state officer counts from rate.com and store in states.db.

Usage:
    python3 check_state_counts.py                # 11 tracked states
    python3 check_state_counts.py --all          # all 50+ states
    python3 check_state_counts.py --dry-run      # preview only, no DB writes
    python3 check_state_counts.py il tx          # specific states only
"""

import os
import re
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from local_scraper import fetch_url
from pipeline import STATE_NAMES

DB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(DB_DIR, 'states.db')


def init_db():
    conn = sqlite3.connect(DB_PATH)
    columns = [d[1] for d in conn.execute("PRAGMA table_info(scraped_states)").fetchall()]
    if 'listed_count' not in columns:
        conn.execute("ALTER TABLE scraped_states ADD COLUMN listed_count INTEGER DEFAULT 0")
        conn.commit()
    conn.close()


def get_tracked_states():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute("SELECT state_code, state_name, total_officers FROM scraped_states").fetchall()
    conn.close()
    return [{'code': r[0], 'name': r[1], 'scraped': r[2]} for r in rows]


def update_listed_count(state_code, count):
    conn = sqlite3.connect(DB_PATH)
    conn.execute("UPDATE scraped_states SET listed_count = ? WHERE state_code = ?", (count, state_code))
    conn.commit()
    conn.close()


def extract_officer_count(html):
    m = re.search(r'header-large[^>]*>(?:[^<]*<!--[^>]*-->)*\s*([\d,]+)(?:[^<]*<!--[^>]*-->)*\s*Loan\s*Officer', html)
    if m:
        return int(m.group(1).replace(',', ''))
    return None


def fetch_state_count(state_code):
    url = f"https://www.rate.com/loan-officers/{state_code}"
    result = fetch_url(url, label=f"{state_code}_count")
    if result is None:
        return None
    return extract_officer_count(result[0]['html'])


def main():
    dry_run = '--dry-run' in sys.argv
    do_all = '--all' in sys.argv
    
    args = [a.lower() for a in sys.argv[1:] if not a.startswith('--')]
    
    init_db()
    
    if args:
        states = [{'code': c, 'name': STATE_NAMES.get(c, c.upper()), 'scraped': None} for c in args]
    elif do_all:
        states = [{'code': c, 'name': n, 'scraped': None} for c, n in STATE_NAMES.items()]
    else:
        states = get_tracked_states()
    
    if not states:
        print("No states to process.")
        sys.exit(1)
    
    results = []
    
    print(f"{'Code':4s} {'State':20s} {'Listed':>7s} {'Scraped':>7s} {'Delta':>6s}")
    print("-" * 46)
    
    for s in states:
        code = s['code']
        name = s['name']
        print(f"  Fetching {name} ({code.upper()})...", end=' ')
        sys.stdout.flush()
        
        count = fetch_state_count(code)
        
        if count is None:
            print("ERROR or 404")
            results.append({'code': code, 'name': name, 'listed': None, 'scraped': s['scraped']})
            continue
        
        print(f"{count}")
        
        if not dry_run:
            update_listed_count(code, count)
        
        results.append({'code': code, 'name': name, 'listed': count, 'scraped': s['scraped']})
    
    print()
    print(f"{'Code':4s} {'State':20s} {'Listed':>7s} {'Scraped':>7s} {'Delta':>6s}")
    print("-" * 46)
    
    total_listed = 0
    total_scraped = 0
    
    for r in results:
        listed = r['listed'] if r['listed'] is not None else 0
        scraped = r['scraped'] if r['scraped'] is not None else 0
        delta_str = f"{listed - scraped:+d}" if r['listed'] is not None and r['scraped'] is not None else "N/A"
        listed_str = str(r['listed']) if r['listed'] is not None else "ERROR"
        scraped_str = str(r['scraped']) if r['scraped'] is not None else "N/A"
        print(f"{r['code']:4s} {r['name']:20s} {listed_str:>7s} {scraped_str:>7s} {delta_str:>6s}")
        if r['listed'] is not None:
            total_listed += r['listed']
        if r['scraped'] is not None:
            total_scraped += r['scraped']
    
    print("-" * 46)
    print(f"{'':4s} {'Total':20s} {total_listed:>7d} {total_scraped:>7d} {total_listed - total_scraped:+d}")
    
    if dry_run:
        print("\n[Dry run — no values written to database]")


if __name__ == '__main__':
    main()
