#!/usr/bin/env python3
"""Re-scrape officers missing phone data for any state, update sheet by NMLS ID.

Phases:
  1. City raw HTML: fills office from branch phone if profile scrape missed it
  2. Local re-scrape: re-fetches profiles with retries
  3. Save updated clean JSON + backup
  4. Sheet update: matches rows by NMLS ID col (C), updates only changed cells

Usage:
    python3 rate_scrapper/retry_phones.py <STATE_CODE>

    # Sheet-only (re-push from already-saved JSON):
    python3 rate_scrapper/retry_phones.py <STATE_CODE> --sheet-only

Examples:
    python3 rate_scrapper/retry_phones.py nj
    python3 rate_scrapper/retry_phones.py tx --sheet-only
"""

import json
import os
import re
import sys
import time
from glob import glob

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scrape_state import run_actor_scrape, extract_profile_data

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.join(SCRIPT_DIR, '..')
TMP_DIR = os.path.join(SCRIPT_DIR, 'tmp')

OAUTH_CLIENT = os.path.join(BASE_DIR, 'oauth_client.json')
OAUTH_TOKEN = '/home/julio/projects/NMLS_lead_gen/oauth_token.json'

SHEET_ID = '1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA'
SHEET_RANGE = 'Officers!A:G'


MAX_RETRIES = 2
RETRY_DELAY_SEC = 5

# State name lookup for sheet filtering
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

# ── Phase 1: City Raw HTML ──────────────────────────────────────────────

def extract_branch_phones_from_raw(raw_data):
    result = {}
    for entry in raw_data:
        html = entry.get('html', '')
        if not html:
            continue
        blocks = re.split(r'<li\s+data-testid="lo-\d+"', html)
        for block in blocks:
            if not block.strip():
                continue
            nmls_ids = re.findall(r'/loan-officers/[a-z\-]+-(\d+)', block)
            phones = re.findall(
                r'<a[^>]*class="lo-info phone"[^>]*>\s*(\(?\d{3}\)?\s*\d{3}[-.\s]?\d{4})\s*</a>',
                block
            )
            if nmls_ids and phones:
                for nmls in nmls_ids:
                    if nmls not in result:
                        result[nmls] = phones[0]
    return result


def load_raw_files(state_code):
    raw = []
    for path in sorted(glob(os.path.join(TMP_DIR, f'{state_code}_*_raw.json'))):
        if 'state_raw' in os.path.basename(path):
            continue
        try:
            with open(path) as f:
                d = json.load(f)
                raw.extend(d if isinstance(d, list) else [d])
        except (json.JSONDecodeError, IOError) as e:
            print(f"  Warning: {path}: {e}")
    return raw

# ── Phase 2: Local Re-scrape ────────────────────────────────────────────

def rescrape_profile(officer):
    url = officer['url']
    for attempt in range(1, MAX_RETRIES + 1):
        print(f"    attempt {attempt}/{MAX_RETRIES}...")
        data = run_actor_scrape(url, f"retry_{officer['nmls_id']}")
        if data:
            officer = extract_profile_data(data, officer)
            if officer.get('phone_office') or officer.get('phone_mobile'):
                return officer
        if attempt < MAX_RETRIES:
            print(f"    waiting {RETRY_DELAY_SEC}s...")
            time.sleep(RETRY_DELAY_SEC)
    return officer

# ── Sheet: Targeted NMLS-ID Update ──────────────────────────────────────

def connect_sheets():
    with open(OAUTH_TOKEN) as f:
        tok = json.load(f)
    with open(OAUTH_CLIENT) as f:
        cli = json.load(f)['installed']
    creds = Credentials(
        token=tok['token'], refresh_token=tok['refresh_token'],
        token_uri=cli['token_uri'], client_id=cli['client_id'],
        client_secret=cli['client_secret'], scopes=tok['scopes']
    )
    return build('sheets', 'v4', credentials=creds)


def update_sheet_by_nmls(service, updated_officers):
    print("\n[Sheet] Reading current sheet rows...")
    result = service.spreadsheets().values().get(
        spreadsheetId=SHEET_ID, range=SHEET_RANGE
    ).execute()
    rows = result.get('values', [])
    if not rows:
        print("  Sheet empty, nothing to update")
        return

    header = rows[0]
    print(f"  Header: {header}")
    print(f"  Data rows: {len(rows) - 1}")

    nmls_col = 2
    sheet_nmls_map = {}
    for i, row in enumerate(rows[1:], start=2):
        if len(row) > nmls_col:
            nid = row[nmls_col].strip()
            if nid:
                sheet_nmls_map[nid] = i

    updates = []
    for o in updated_officers:
        nid = o['nmls_id']
        row_num = sheet_nmls_map.get(nid)
        if not row_num:
            print(f"  NMLS {nid} ({o['name']}) not found in sheet, skipping")
            continue

        sheet_row = rows[row_num - 1] if row_num - 1 < len(rows) else []

        old_office = sheet_row[3].strip() if len(sheet_row) > 3 else ''
        old_mobile = sheet_row[4].strip() if len(sheet_row) > 4 else ''
        old_email  = sheet_row[5].strip() if len(sheet_row) > 5 else ''

        new_office = o.get('phone_office', '').strip()
        new_mobile = o.get('phone_mobile', '').strip()
        new_email  = o.get('email', '').strip()

        if new_office and new_office != old_office:
            updates.append({'range': f'Officers!D{row_num}', 'values': [[new_office]]})
        if new_mobile and new_mobile != old_mobile:
            updates.append({'range': f'Officers!E{row_num}', 'values': [[new_mobile]]})
        if new_email and new_email != old_email:
            updates.append({'range': f'Officers!F{row_num}', 'values': [[new_email]]})

    if not updates:
        print("  No cells need updating")
        return

    print(f"  Updating {len(updates)} cell(s) in the sheet...")
    try:
        body = {'valueInputOption': 'USER_ENTERED', 'data': updates}
        service.spreadsheets().values().batchUpdate(
            spreadsheetId=SHEET_ID, body=body
        ).execute()
        print(f"  Done")
    except Exception as e:
        print(f"  batchUpdate failed: {e}, trying individual...")
        ok = 0
        for u in updates:
            try:
                service.spreadsheets().values().update(
                    spreadsheetId=SHEET_ID, range=u['range'],
                    body={'values': u['values']},
                    valueInputOption='USER_ENTERED'
                ).execute()
                ok += 1
            except Exception as e2:
                print(f"    row {u['range']}: {e2}")
        print(f"  Updated {ok}/{len(updates)} cells (individual)")

    print(f"  Sheet: https://docs.google.com/spreadsheets/d/{SHEET_ID}")

# ── Main ─────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith('--'):
        print("Usage: python3 retry_phones.py <STATE_CODE> [--sheet-only]")
        sys.exit(1)

    state_code = sys.argv[1].lower()
    CLEAN_JSON = os.path.join(TMP_DIR, f'{state_code}_loan_officers_clean.json')
    state_name = STATE_NAMES.get(state_code, state_code.upper())

    print("=" * 70)
    print(f"RETRY MISSING PHONES — {state_name} ({state_code.upper()})")
    print("=" * 70)

    print(f"\n[1] Loading {CLEAN_JSON}...")
    with open(CLEAN_JSON) as f:
        officers = json.load(f)
    print(f"  Total: {len(officers)}")

    missing = [o for o in officers
               if not o.get('phone_office', '') or not o.get('phone_mobile', '')]
    print(f"  Missing phones: {len(missing)}")
    for o in missing:
        print(f"    NMLS {o['nmls_id']:8s} {o['name']:25s}  "
              f"office={'ok' if o['phone_office'] else '--'}  "
              f"mobile={'ok' if o['phone_mobile'] else '--'}")

    if not missing:
        print("\nAll done. Exiting.")
        return

    track = {o['nmls_id']: dict(o) for o in missing}

    print(f"\n[2] Phase 1: City raw HTML branch phones...")
    raw_data = load_raw_files(state_code)
    branch = extract_branch_phones_from_raw(raw_data)
    p1 = 0
    for o in missing:
        n = o['nmls_id']
        if n in branch and not o.get('phone_office', ''):
            o['phone_office'] = branch[n]
            print(f"  NMLS {n}: office -> {branch[n]}")
            p1 += 1
    print(f"  Phase 1 filled {p1} office phone(s)")

    still = [o for o in missing
             if not o.get('phone_office', '') or not o.get('phone_mobile', '')]
    print(f"  Still missing after Phase 1: {len(still)}")

    print(f"\n[3] Phase 2: Local re-scrape ({len(still)} profiles)...")

    filled = 0
    failed = []
    for i, o in enumerate(still):
        print(f"\n  [{i+1}/{len(still)}] {o['name']} (NMLS {o['nmls_id']})")
        orig = dict(o)
        o = rescrape_profile(o)

        bits = []
        if o.get('phone_office') and not orig.get('phone_office'):
            bits.append(f"office={o['phone_office']}")
        elif o.get('phone_office') and orig.get('phone_office') and o['phone_office'] != orig['phone_office']:
            bits.append(f"office: {orig['phone_office']}->{o['phone_office']}")
        if o.get('phone_mobile') and not orig.get('phone_mobile'):
            bits.append(f"mobile={o['phone_mobile']}")
        if o.get('phone_mobile') and orig.get('phone_mobile') and o['phone_mobile'] != orig['phone_mobile']:
            bits.append(f"mobile: {orig['phone_mobile']}->{o['phone_mobile']}")
        if o.get('email') and orig.get('email') and o['email'] != orig['email']:
            bits.append(f"email: {orig['email']}->{o['email']}")

        if bits:
            print(f"    {' | '.join(bits)}")
            filled += 1
        else:
            print(f"    no new data")
            failed.append(o['nmls_id'])

        for mo in officers:
            if mo['nmls_id'] == o['nmls_id']:
                mo.update(o)
                break

    print(f"\n  Phase 2: {filled} filled, {len(failed)} failed")
    if failed:
        print(f"  Failed: {', '.join(failed)}")

    print(f"\n[Save] Backing up and writing updated JSON...")
    backup = CLEAN_JSON.replace('.json', '_pre_retry.json')
    if os.path.exists(backup):
        backup = CLEAN_JSON.replace('.json', f'_pre_retry_{int(time.time())}.json')
    os.rename(CLEAN_JSON, backup)
    print(f"  Backup: {backup}")
    with open(CLEAN_JSON, 'w') as f:
        json.dump(officers, f, indent=2)
    print(f"  Saved: {CLEAN_JSON}")

    changed_officers = []
    for o in officers:
        n = o['nmls_id']
        if n in track:
            old = track[n]
            if (o.get('phone_office') != old.get('phone_office') or
                o.get('phone_mobile') != old.get('phone_mobile') or
                o.get('email') != old.get('email')):
                changed_officers.append(o)
    print(f"\n  Officers with changed data: {len(changed_officers)}")

    try:
        service = connect_sheets()
        update_sheet_by_nmls(service, changed_officers)
    except Exception as e:
        print(f"  Sheet update failed: {e}")
        print(f"  Data safe in {CLEAN_JSON}")
        print(f"  Re-run with: python3 {__file__} {state_code} --sheet-only")

    complete = sum(1 for o in officers
                   if o.get('phone_office', '') and o.get('phone_mobile', ''))
    print(f"\n{'=' * 70}")
    print("SUMMARY")
    print(f"{'=' * 70}")
    print(f"  Phase 1 (city HTML): +{p1} office phone(s)")
    print(f"  Phase 2 (local):     +{filled} profile(s)")
    print(f"  Still failed:        {len(failed)}")
    print(f"  Complete (both):     {complete}/{len(officers)}")
    if failed:
        print(f"  Manual:              {', '.join(failed)}")
    print()


if __name__ == '__main__':
    if '--sheet-only' in sys.argv:
        idx = sys.argv.index('--sheet-only')
        if idx < 1:
            print("Usage: python3 retry_phones.py <STATE_CODE> --sheet-only")
            sys.exit(1)
        state_code = sys.argv[idx - 1].lower()
        CLEAN_JSON = os.path.join(TMP_DIR, f'{state_code}_loan_officers_clean.json')
        with open(CLEAN_JSON) as f:
            officers = json.load(f)
        service = connect_sheets()
        backup = CLEAN_JSON.replace('.json', '_pre_retry.json')
        if os.path.exists(backup):
            with open(backup) as f:
                old_list = json.load(f)
            old_map = {o['nmls_id']: o for o in old_list}
            changed = []
            for o in officers:
                old = old_map.get(o['nmls_id'], {})
                if (o.get('phone_office') != old.get('phone_office') or
                    o.get('phone_mobile') != old.get('phone_mobile') or
                    o.get('email') != old.get('email')):
                    changed.append(o)
            update_sheet_by_nmls(service, changed)
        else:
            state_name = STATE_NAMES.get(state_code, state_code.upper())
            target = [o for o in officers if o.get('state') == state_name]
            print(f"No backup found. Updating all {state_code.upper()} officers ({len(target)})...")
            update_sheet_by_nmls(service, target)
        sys.exit(0)

    main()
