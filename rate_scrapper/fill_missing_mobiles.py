#!/usr/bin/env python3
"""
Fill Missing Mobile Numbers — Rate_Mlos Sheet

Scans the Rate_Mlos Google Sheet (Officers tab) for rows where phone_mobile (col E)
is empty, looks up the mobile number from clean JSON files or raw HTML city files,
and updates the sheet by matching NMLS ID (col C).

Usage:
    python3 rate_scrapper/fill_missing_mobiles.py

Output:
    - rate_scrapper/tmp/missing_mobiles_found.json  (phone mapping)
    - Console summary of filled / still-missing rows
"""

import json
import os
import re
import sys
from glob import glob
from html.parser import HTMLParser

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

# ── Paths ──────────────────────────────────────────────────────────────────
SCRAPER_DIR = os.path.dirname(os.path.abspath(__file__))
TMP_DIR = os.path.join(SCRAPER_DIR, 'tmp')
ARCHIVE_DIR = os.path.join(TMP_DIR, 'archive')
OAUTH_CLIENT = os.path.join(SCRAPER_DIR, 'oauth_client.json')
OAUTH_TOKEN = '/home/julio/projects/NMLS_lead_gen/oauth_token.json'

SHEET_ID = '1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA'
SHEET_RANGE = 'Officers!A:G'

OUTPUT_MAPPING = os.path.join(TMP_DIR, 'missing_mobiles_found.json')

# ── Clean JSON file paths ──────────────────────────────────────────────────
CLEAN_FILES = [
    os.path.join(TMP_DIR, 'tx_loan_officers_clean.json'),
    os.path.join(ARCHIVE_DIR, 'ak_loan_officers_clean.json'),
    os.path.join(ARCHIVE_DIR, 'az_loan_officers_clean.json'),
    os.path.join(ARCHIVE_DIR, 'fl_loan_officers_clean.json'),   # has data despite plan note
]

# ── Raw HTML file patterns ──────────────────────────────────────────────────
RAW_PATTERNS = [
    os.path.join(TMP_DIR, 'tx_*_raw.json'),
    os.path.join(ARCHIVE_DIR, 'ak_*_raw.json'),
    os.path.join(ARCHIVE_DIR, 'az_*_raw.json'),
    os.path.join(ARCHIVE_DIR, 'fl_*_raw.json'),
]

# ── Helpers ─────────────────────────────────────────────────────────────────

def connect_sheets():
    """Authenticate and return Google Sheets service."""
    with open(OAUTH_TOKEN) as f:
        token_data = json.load(f)
    with open(OAUTH_CLIENT) as f:
        client_data = json.load(f)['installed']

    creds = Credentials(
        token=token_data['token'],
        refresh_token=token_data['refresh_token'],
        token_uri=client_data['token_uri'],
        client_id=client_data['client_id'],
        client_secret=client_data['client_secret'],
        scopes=token_data['scopes']
    )
    return build('sheets', 'v4', credentials=creds)


class PhoneHtmlParser(HTMLParser):
    """
    Parses a raw HTML chunk for phone numbers and NMLS IDs.
    Extracts phone from <a class="lo-info phone">(XXX) XXX-XXXX</a>
    and NMLS from "NMLS # 123456" text.
    """
    def __init__(self):
        super().__init__()
        self.in_phone_tag = False
        self.phone_tag_class = None
        self.current_text = ''
        self.phones = []       # list of phone strings found
        self.nmls_ids = []     # list of NMLS IDs found
        self._capture_text = False
        self._tag_stack = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        classes = attrs_dict.get('class', '')
        if tag == 'a' and 'lo-info' in classes and 'phone' in classes:
            self.in_phone_tag = True
            self._capture_text = True
        # Track all tags for context
        self._tag_stack.append(tag)

    def handle_endtag(self, tag):
        if tag == 'a' and self.in_phone_tag:
            self.in_phone_tag = False
            self._capture_text = False
        if self._tag_stack and self._tag_stack[-1] == tag:
            self._tag_stack.pop()

    def handle_data(self, data):
        # Extract NMLS IDs from text like "NMLS # 453666"
        nmls_matches = re.findall(r'NMLS\s*#\s*(\d+)', data)
        self.nmls_ids.extend(nmls_matches)

        # Extract phone numbers from inside phone tags
        if self._capture_text:
            stripped = data.strip()
            if stripped and re.search(r'\(\d{3}\)\s*\d{3}-\d{4}', stripped):
                self.phones.append(stripped)


def extract_phones_from_raw(raw_data, target_nmls_set):
    """
    Given raw JSON city data (list of {uid, url, html}) and a set of NMLS IDs,
    return a dict of {nmls_id: phone_number} found in the HTML.
    """
    result = {}
    for city_entry in raw_data:
        html = city_entry.get('html', '')
        if not html:
            continue

        # Split HTML into individual officer LI blocks for association
        # Each officer is in <li data-testid="lo-N">
        blocks = re.split(r'<li\s+data-testid="lo-\d+"', html)
        for block in blocks:
            if not block.strip():
                continue

            parser = PhoneHtmlParser()
            parser.feed(block)
            parser.close()

            # Get phones and NMLS IDs from this block
            block_nmls = list(set(parser.nmls_ids))
            block_phones = list(set(parser.phones))

            if not block_nmls or not block_phones:
                continue

            # Check if any NMLS in this block is one we're looking for
            for nmls in block_nmls:
                nmls_str = nmls.strip()
                if nmls_str in target_nmls_set and nmls_str not in result:
                    # Use the first phone found in the block
                    result[nmls_str] = block_phones[0]

    return result


def load_clean_data(file_path):
    """Load a clean JSON file and return a dict of nmls_id -> entry with phone_mobile."""
    if not os.path.exists(file_path):
        print(f"  ⚠ Clean file not found: {file_path}")
        return {}
    with open(file_path) as f:
        data = json.load(f)
    lookup = {}
    for entry in data:
        nmls = entry.get('nmls_id', '').strip()
        mobile = entry.get('phone_mobile', '').strip()
        if nmls and mobile:
            lookup[nmls] = mobile
    return lookup


def load_raw_files(raw_patterns):
    """Load all raw JSON files matching the given patterns."""
    raw_entries = []
    for pattern in raw_patterns:
        for path in glob(pattern):
            try:
                with open(path) as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        raw_entries.extend(data)
                    else:
                        raw_entries.append(data)
            except (json.JSONDecodeError, IOError) as e:
                print(f"  ⚠ Error reading {path}: {e}")
    return raw_entries


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    print("=" * 70)
    print("FILL MISSING MOBILE NUMBERS — Rate_Mlos Sheet")
    print("=" * 70)

    # ── Step 1: Connect to Google Sheets ────────────────────────────────────
    print("\n[1/5] Connecting to Google Sheets...")
    try:
        service = connect_sheets()
        print("  ✅ Connected")
    except Exception as e:
        print(f"  ❌ Failed to connect: {e}")
        sys.exit(1)

    # ── Step 2: Read sheet, find empty mobiles ──────────────────────────────
    print("\n[2/5] Reading sheet for rows with empty phone_mobile...")
    try:
        result = service.spreadsheets().values().get(
            spreadsheetId=SHEET_ID,
            range=SHEET_RANGE
        ).execute()
        rows = result.get('values', [])
    except Exception as e:
        print(f"  ❌ Failed to read sheet: {e}")
        sys.exit(1)

    if not rows:
        print("  ⚠ Sheet is empty")
        sys.exit(0)

    header = rows[0] if rows else []
    print(f"  Header: {header}")
    print(f"  Total rows (incl header): {len(rows)}")

    # Collect missing mobiles: {nmls_id: {row, name, state}}
    nmls_col = 2   # C
    mobile_col = 4  # E
    missing = {}    # nmls_id -> {row, name, state}

    for i, row in enumerate(rows[1:], start=2):  # row 1 is header, data starts at row 2
        if len(row) <= mobile_col:
            # No phone_mobile column at all → definitely missing
            nmls_id = row[nmls_col].strip() if len(row) > nmls_col else ''
            name = row[0].strip() if len(row) > 0 else ''
            state = row[1].strip() if len(row) > 1 else ''
            if nmls_id:
                missing[nmls_id] = {'row': i, 'name': name, 'state': state}
        else:
            mobile = row[mobile_col].strip()
            if not mobile:
                nmls_id = row[nmls_col].strip() if len(row) > nmls_col else ''
                name = row[0].strip() if len(row) > 0 else ''
                state = row[1].strip() if len(row) > 1 else ''
                if nmls_id:
                    missing[nmls_id] = {'row': i, 'name': name, 'state': state}

    if not missing:
        print("\n  🎉 All rows already have phone_mobile filled! Nothing to do.")
        sys.exit(0)

    print(f"  Found {len(missing)} rows with missing phone_mobile")

    # Group by state for reporting
    state_counts = {}
    for info in missing.values():
        st = info['state']
        state_counts[st] = state_counts.get(st, 0) + 1
    for st, cnt in sorted(state_counts.items()):
        print(f"    {st}: {cnt}")

    # ── Step 3: Lookup from clean JSON files ────────────────────────────────
    print("\n[3/5] Looking up phones from clean JSON files...")
    phone_map = {}
    remaining = set(missing.keys())

    for cf_path in CLEAN_FILES:
        lookup = load_clean_data(cf_path)
        found_in_file = 0
        for nmls in list(remaining):
            if nmls in lookup:
                phone_map[nmls] = lookup[nmls]
                remaining.remove(nmls)
                found_in_file += 1
        if found_in_file > 0:
            print(f"  ✅ Found {found_in_file} phones in {os.path.basename(cf_path)}")

    found_from_clean = len(phone_map)
    print(f"\n  Found {found_from_clean} phones from clean files")
    print(f"  Still missing: {len(remaining)}")

    # ── Step 4: Fallback — extract from raw HTML files ──────────────────────
    if remaining:
        print("\n[4/5] Scanning raw HTML files for remaining phones...")
        raw_data = load_raw_files(RAW_PATTERNS)
        if raw_data:
            raw_phones = extract_phones_from_raw(raw_data, remaining)
            for nmls, phone in raw_phones.items():
                if nmls in remaining:
                    phone_map[nmls] = phone
                    remaining.remove(nmls)
            print(f"  ✅ Found {len(raw_phones)} phones from raw HTML files")
        else:
            print("  ⚠ No raw HTML files found")
    else:
        print("\n[4/5] All phones found, skipping raw HTML scan")

    # ── Step 5: Save mapping JSON ──────────────────────────────────────────
    print(f"\n[5/5] Saving phone mapping to {OUTPUT_MAPPING}...")
    with open(OUTPUT_MAPPING, 'w') as f:
        json.dump(phone_map, f, indent=2)
    print(f"  ✅ Saved {len(phone_map)} phone entries")

    # ── Step 6: Update Google Sheet ─────────────────────────────────────────
    if phone_map:
        print("\n[6/5] Updating Google Sheet with found phones...")
        updates = []
        for nmls_id, phone in phone_map.items():
            info = missing.get(nmls_id)
            if info:
                row = info['row']
                updates.append({
                    'range': f'Officers!E{row}',
                    'values': [[phone]]
                })

        if updates:
            try:
                # Batch update for efficiency
                body = {'valueInputOption': 'USER_ENTERED', 'data': updates}
                service.spreadsheets().values().batchUpdate(
                    spreadsheetId=SHEET_ID,
                    body=body
                ).execute()
                print(f"  ✅ Updated {len(updates)} cells in the sheet")
            except Exception as e:
                print(f"  ❌ Failed to update sheet: {e}")
                # Fall back to individual updates
                print("  Trying individual updates...")
                success = 0
                for upd in updates:
                    try:
                        service.spreadsheets().values().update(
                            spreadsheetId=SHEET_ID,
                            range=upd['range'],
                            body={'values': upd['values']},
                            valueInputOption='USER_ENTERED'
                        ).execute()
                        success += 1
                    except Exception as e2:
                        print(f"  ❌ Failed row {upd['range']}: {e2}")
                print(f"  ✅ Updated {success}/{len(updates)} cells (individual mode)")

    # ── Summary ─────────────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"  Total missing mobile rows:  {len(missing)}")
    print(f"  Filled from clean files:    {found_from_clean}")
    print(f"  Filled from raw HTML:       {len(phone_map) - found_from_clean}")
    print(f"  Total filled:               {len(phone_map)}")
    print(f"  Still missing (no source):  {len(remaining)}")

    if remaining:
        print("\n  Still-missing NMLS IDs (no local data source):")
        # Group still-missing by state
        still_by_state = {}
        for nmls in sorted(remaining):
            info = missing.get(nmls, {})
            st = info.get('state', '?')
            still_by_state.setdefault(st, []).append(nmls)
        for st, ids in sorted(still_by_state.items()):
            print(f"    {st} ({len(ids)}): {', '.join(ids)}")
        if 'California' in still_by_state or 'Alabama' in still_by_state or 'Hawaii' in still_by_state:
            print("\n  ℹ️ CA, AL, HI were scraped via Firecrawl and have no local data files.")
            print("    These cannot be filled from local sources.")

    print("\n✅ Done!")


if __name__ == '__main__':
    main()
