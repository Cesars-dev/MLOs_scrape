#!/usr/bin/env python3
"""Pipeline orchestrator for rate.com MLO scraping.

Drives the full 3-step scrape sequence for a US state with SQLite tracking,
checkpoint reporting every 10 profiles, and automatic archiving of raw files
after completion.

Usage:
    python3 pipeline.py <STATE_CODE>           # Scrape a state
    python3 pipeline.py <STATE_CODE> --resume  # Resume interrupted state
    python3 pipeline.py <STATE_CODE> --force   # Re-scrape even if done
    python3 pipeline.py --list                 # Show pending/completed states
"""

import json
import os
import re
import shutil
import sys
import time
from datetime import datetime
from glob import glob

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from db import init_db, get_state, upsert_state, get_pending_states, get_all_states
from scrape_state import (
    TMP_DIR,
    run_actor_scrape,
    extract_cities_from_state_page,
    extract_officers_from_city_page,
    extract_profile_data,
    build_city_phone_lookup,
)
from import_ca_batch import import_to_sheet

STATE_NAMES = {
    "ak": "Alaska", "al": "Alabama", "ar": "Arkansas", "az": "Arizona",
    "ca": "California", "co": "Colorado", "ct": "Connecticut",
    "de": "Delaware", "fl": "Florida", "ga": "Georgia", "hi": "Hawaii",
    "ia": "Iowa", "id": "Idaho", "il": "Illinois", "in": "Indiana",
    "ks": "Kansas", "ky": "Kentucky", "la": "Louisiana", "ma": "Massachusetts",
    "md": "Maryland", "me": "Maine", "mi": "Michigan", "mn": "Minnesota",
    "mo": "Missouri", "ms": "Mississippi", "mt": "Montana", "nc": "North Carolina",
    "nd": "North Dakota", "ne": "Nebraska", "nh": "New Hampshire",
    "nj": "New Jersey", "nm": "New Mexico", "nv": "Nevada", "ny": "New York",
    "oh": "Ohio", "ok": "Oklahoma", "or": "Oregon", "pa": "Pennsylvania",
    "ri": "Rhode Island", "sc": "South Carolina", "sd": "South Dakota",
    "tn": "Tennessee", "tx": "Texas", "ut": "Utah", "va": "Virginia",
    "vt": "Vermont", "wa": "Washington", "wi": "Wisconsin", "wv": "West Virginia",
    "wy": "Wyoming", "dc": "District of Columbia",
}


def load_latest_checkpoint(state_code):
    """Load the most recent checkpoint file, returns (enriched_list, count_done)."""
    checkpoints = sorted(glob(os.path.join(TMP_DIR, f'{state_code}_checkpoint_*.json')))
    if not checkpoints:
        return [], 0
    latest = checkpoints[-1]
    with open(latest) as f:
        data = json.load(f)
    count = int(re.search(r'_checkpoint_(\d+)\.json', os.path.basename(latest)).group(1))
    print(f"  Loaded checkpoint: {os.path.basename(latest)} ({count} profiles done)")
    return data, count


def main():
    if '--list' in sys.argv:
        init_db()
        states = get_all_states()
        if not states:
            print("No states in database. Run seed first or scrape a state.")
            return
        print(f"{'Code':4s} {'Name':20s} {'Status':20s}")
        print("-" * 46)
        for s in states:
            print(f"{s['code']:4s} {s['name']:20s} {s['status']:20s}")
        pending = get_pending_states()
        print(f"\nPending: {len(pending)}  Total: {len(states)}")
        return

    if len(sys.argv) < 2 or sys.argv[1].startswith('--'):
        print(__doc__)
        sys.exit(1)

    state_code = sys.argv[1].lower()
    state_name = STATE_NAMES.get(state_code, state_code.upper())
    resume_mode = '--resume' in sys.argv
    force_mode = '--force' in sys.argv
    sheet_only = '--sheet-only' in sys.argv

    init_db()

    # ── Check state status ────────────────────────────────────────────────
    state_row = get_state(state_code)
    if state_row and state_row['status'] == 'done' and not force_mode and not sheet_only:
        print(f"State {state_code.upper()} ({state_name}) is already done.")
        print(f"  Clean JSON: {state_row.get('clean_json_path', 'N/A')}")
        print(f"  Use --force to re-scrape, or --sheet-only to re-import.")
        return

    if sheet_only:
        do_sheet_import(state_code, state_name)
        return

    print(f"\n{'=' * 60}")
    print(f"PIPELINE — {state_name} ({state_code.upper()})")
    print(f"{'=' * 60}")

    now_iso = datetime.now().isoformat()
    upsert_state(state_code, state_name=state_name, status='scraping_cities',
                 started_at=now_iso)

    # ── Step 1: Scrape state index page ───────────────────────────────────
    state_url = f"https://www.rate.com/loan-officers/{state_code}"
    print(f"\nStep 1: State index -> {state_url}")

    data = run_actor_scrape(state_url, f"{state_code}_index")
    if data is None:
        print("  All keys exhausted. Cannot scrape state index. Aborting.")
        upsert_state(state_code, status='failed')
        sys.exit(1)

    cities = extract_cities_from_state_page(data, state_code)
    os.makedirs(TMP_DIR, exist_ok=True)
    with open(os.path.join(TMP_DIR, f"{state_code}_state_raw.json"), 'w') as f:
        json.dump(data, f, indent=2, default=str)

    print(f"  Cities found: {len(cities)}")
    for c in cities:
        print(f"    {c['name']:20s} {c['url']}")

    if not cities:
        print("  No cities found. Aborting.")
        upsert_state(state_code, status='failed')
        sys.exit(1)

    # ── Step 2: Scrape each city page ─────────────────────────────────────
    all_officers = []
    print(f"\nStep 2: Scrape {len(cities)} city pages")

    for city in cities:
        print(f"\n  City: {city['name']}")
        data = run_actor_scrape(city['url'], f"{state_code}_{city['slug']}")
        if data is None:
            print(f"  All keys exhausted on city {city['name']}. Aborting.")
            upsert_state(state_code, status='failed')
            sys.exit(1)

        officers = extract_officers_from_city_page(data, state_name)
        with open(os.path.join(TMP_DIR, f"{state_code}_{city['slug']}_raw.json"), 'w') as f:
            json.dump(data, f, indent=2, default=str)

        for o in officers:
            o['phone_office'] = o.get('phone_office', "") or ""
            o['phone_mobile'] = o.get('phone_mobile', "") or ""
            o['email'] = o.get('email', "") or ""
            o['website'] = "rate.com"
            all_officers.append(o)
            print(f"    {o['nmls_id']:8s} {o['name']}")

    seen = set()
    unique_officers = []
    for o in all_officers:
        if o['nmls_id'] not in seen:
            seen.add(o['nmls_id'])
            unique_officers.append(o)
    all_officers = unique_officers

    print(f"\n  Total unique officers: {len(all_officers)}")

    if not all_officers:
        print("  No officers found. Aborting.")
        upsert_state(state_code, status='no_officers')
        sys.exit(1)

    inter_path = os.path.join(TMP_DIR, f"{state_code}_city_extraction.json")
    with open(inter_path, 'w') as f:
        json.dump(all_officers, f, indent=2)
    print(f"  Intermediate: {inter_path}")

    upsert_state(state_code, total_officers=len(all_officers), status='enriching')

    # ── Step 3: Profile Enrichment ────────────────────────────────────────
    print(f"\nStep 3: Enrich {len(all_officers)} officers from profiles")

    city_phone_lookup = build_city_phone_lookup(state_code)
    if city_phone_lookup:
        print(f"  City phone fallback ready: {len(city_phone_lookup)} officers mapped")

    # Load checkpoint if resuming
    enriched = []
    start_index = 0
    if resume_mode:
        checkpoint_data, done_count = load_latest_checkpoint(state_code)
        if checkpoint_data:
            enriched = checkpoint_data
            start_index = done_count
            print(f"  Resuming from officer {start_index + 1}/{len(all_officers)}")

    enrichment_start = time.time()
    last_heartbeat = time.time()
    for i in range(start_index, len(all_officers)):
        officer = dict(all_officers[i])
        print(f"\n  [{i + 1}/{len(all_officers)}] {officer['name']} (NMLS {officer['nmls_id']})")

        now = time.time()
        if now - last_heartbeat >= 300:
            elapsed = now - enrichment_start
            done = i + 1 - start_index
            rate = done / (elapsed / 60) if elapsed > 0 else 0
            remaining = len(all_officers) - (i + 1)
            eta_min = remaining / rate if rate > 0 else 0
            print(f"\n  --- HEARTBEAT [{(i+1)}/{len(all_officers)}] | "
                  f"{rate:.1f}/min | elapsed {elapsed/60:.0f}min | "
                  f"ETA {eta_min:.0f}min ---\n")
            last_heartbeat = now

        data = run_actor_scrape(
            officer['url'], f"{state_code}_{officer['nmls_id']}"
        )

        if data is None:
            print(f"  All keys exhausted on officer {i + 1}. Saving checkpoint and aborting.")
            cp_path = os.path.join(TMP_DIR, f"{state_code}_checkpoint_{i}.json")
            with open(cp_path, 'w') as f:
                json.dump(enriched, f, indent=2)
            print(f"  Checkpoint saved: {cp_path}")
            upsert_state(state_code, status='enriching')
            sys.exit(1)
        officer = extract_profile_data(data, officer)

        if not officer.get('phone_office') and officer['nmls_id'] in city_phone_lookup:
            officer['phone_office'] = city_phone_lookup[officer['nmls_id']]

        enriched.append(officer)

        status = f"email={'✓' if officer['email'] else '✗'} "
        status += f"office={'✓' if officer['phone_office'] else '✗'} "
        status += f"mobile={'✓' if officer['phone_mobile'] else '✗'}"
        print(f"    {status}")

        profile_num = i + 1
        if profile_num % 10 == 0 or profile_num == len(all_officers):
            elapsed = time.time() - enrichment_start
            rate = profile_num / (elapsed / 60) if elapsed > 0 else 0
            remaining = len(all_officers) - profile_num
            eta_min = remaining / rate if rate > 0 else 0
            print(f"\n  --- CHECKPOINT: {profile_num}/{len(all_officers)} profiles done | "
                  f"{rate:.1f}/min | ETA {eta_min:.0f}min ---")
            cp_path = os.path.join(TMP_DIR, f"{state_code}_checkpoint_{profile_num}.json")
            with open(cp_path, 'w') as f:
                json.dump(enriched, f, indent=2)
            print(f"  Saved checkpoint: {cp_path}\n")

    # ── Save final clean JSON ─────────────────────────────────────────────
    final_path = os.path.join(TMP_DIR, f"{state_code}_loan_officers_clean.json")
    with open(final_path, 'w') as f:
        json.dump(enriched, f, indent=2)

    with_email = sum(1 for o in enriched if o.get('email'))
    with_office = sum(1 for o in enriched if o.get('phone_office'))
    with_mobile = sum(1 for o in enriched if o.get('phone_mobile'))

    upsert_state(state_code,
                 clean_json_path=final_path,
                 total_officers=len(enriched),
                 with_email=with_email,
                 with_office=with_office,
                 with_mobile=with_mobile,
                 status='import_pending')

    print(f"\n{'=' * 60}")
    print(f"✅ Saved {len(enriched)} officers to {final_path}")
    print(f"   With email:  {with_email}")
    print(f"   With office: {with_office}")
    print(f"   With mobile: {with_mobile}")
    print(f"{'=' * 60}")

    # ── Google Sheet Import ───────────────────────────────────────────────
    do_sheet_import(state_code, state_name)

    # ── Archive Raw Files ────────────────────────────────────────────────
    archive_raw_files(state_code)

    upsert_state(state_code, status='done', finished_at=datetime.now().isoformat())

    print(f"\n{'=' * 60}")
    print(f"✅ PIPELINE COMPLETE — {state_name} ({state_code.upper()})")
    print(f"{'=' * 60}")
    print(f"   Officers: {len(enriched)}")
    print(f"   Email:    {with_email}")
    print(f"   Office:   {with_office}")
    print(f"   Mobile:   {with_mobile}")
    print(f"   Clean:    {final_path}")
    print()


def do_sheet_import(state_code, state_name):
    """Import enriched officers to Google Sheet."""
    state_row = get_state(state_code)
    clean_path = state_row.get('clean_json_path') if state_row else None

    if not clean_path or not os.path.exists(clean_path):
        clean_path = os.path.join(TMP_DIR, f"{state_code}_loan_officers_clean.json")
        if not os.path.exists(clean_path):
            print(f"  No clean JSON found at {clean_path}")
            return

    print(f"\n  Google Sheet Import:")
    with open(clean_path) as f:
        officers = json.load(f)

    try:
        count = import_to_sheet(officers)
        upsert_state(state_code, status='imported')
        print(f"  Imported {count} rows to sheet")
    except Exception as e:
        print(f"  Sheet import failed: {e}")
        print(f"  Data safe at {clean_path}")
        print(f"  Retry with: python3 {__file__} {state_code} --sheet-only")
        upsert_state(state_code, status='import_pending')


def archive_raw_files(state_code):
    """Move raw/intermediate files to archive, leave only clean JSON in tmp."""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    archive_dir = os.path.join(TMP_DIR, 'archive', state_code, timestamp)
    os.makedirs(archive_dir, exist_ok=True)

    patterns = [
        f'{state_code}_*_raw.json',
        f'{state_code}_city_extraction.json',
        f'{state_code}_checkpoint_*.json',
        f'{state_code}_*_pre_retry.json',
    ]

    moved = 0
    for pattern in patterns:
        for path in glob(os.path.join(TMP_DIR, pattern)):
            dest = os.path.join(archive_dir, os.path.basename(path))
            shutil.move(path, dest)
            moved += 1

    upsert_state(state_code, archive_path=archive_dir)
    print(f"\n  Archived {moved} files to {archive_dir}")


if __name__ == '__main__':
    main()
