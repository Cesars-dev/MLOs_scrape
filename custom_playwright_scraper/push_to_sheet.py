#!/usr/bin/env python3
"""Push verified MLOs to a Google Sheet — creates a new tab per company.

Reads the verified JSON, creates a new sheet tab named after the company,
copies the same column headers from the existing MLOs tab, and writes data
with clickable NMLS URL hyperlinks.

Usage:
    python3 push_to_sheet.py <verified_json>
    python3 push_to_sheet.py Companies/1st_Choice_Lending_and_Real-Estate_INC_322768.json
"""

import json, os, sys, re
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SHEET_ID = '13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY'
TOKEN_PATH = '/home/julio/projects/NMLS_lead_gen/oauth_token.json'
CLIENT_PATH = '/home/julio/projects/MLOs_scrape/oauth_client.json'
URL_COL = 7
EXTRA_COLS = 3  # columns per extra sponsor (name, state, nmls_id)
BASE_COLS = 11  # A-K

HEADERS = [
    'First name', 'Last name', 'Main phone', 'Secondary phone', 'Additional phone',
    'Email', 'NMLS ID', 'NMLS URL', 'Company', 'State', 'City',
    'Sponsor 2 Name', 'Sponsor 2 State', 'Sponsor 2 NMLS ID',
    'Sponsor 3 Name', 'Sponsor 3 State', 'Sponsor 3 NMLS ID',
    'Sponsor 4 Name', 'Sponsor 4 State', 'Sponsor 4 NMLS ID',
]
MAX_ROW_COL = chr(ord('A') + len(HEADERS) - 1)

def load_creds():
    with open(TOKEN_PATH) as f:
        token_data = json.load(f)
    with open(CLIENT_PATH) as f:
        client_data = json.load(f)['installed']
    return Credentials(
        token=token_data['token'],
        refresh_token=token_data['refresh_token'],
        token_uri=client_data['token_uri'],
        client_id=client_data['client_id'],
        client_secret=client_data['client_secret'],
        scopes=token_data['scopes']
    )

def title_case(s):
    return ' '.join(w[0].upper() + w[1:].lower() for w in s.split() if w)

def parse_name(full_name):
    parts = (full_name or '').strip().split(None, 1)
    first = title_case(parts[0]) if parts else ''
    last = title_case(parts[1]) if len(parts) > 1 else ''
    return first, last

def clean_phones(phones_str):
    all_p = [p.strip() for p in phones_str.split(';') if p.strip()]
    main = all_p[0] if all_p else ''
    secondary = all_p[1] if len(all_p) > 1 else ''
    additional = all_p[2] if len(all_p) > 2 else ''
    return main, secondary, additional

def sanitize_sheet_name(name):
    name = re.sub(r'[^\w\s&\-.,]', '', name)
    return name[:100]

def get_sheet_id_by_title(service, title):
    sheets = service.spreadsheets().get(spreadsheetId=SHEET_ID).execute()
    for sheet in sheets.get('sheets', []):
        props = sheet.get('properties', {})
        if props.get('title') == title:
            return props.get('sheetId')
    return None

def ensure_sheet(service, title):
    existing = get_sheet_id_by_title(service, title)
    if existing is not None:
        print(f"Sheet '{title}' already exists (GID {existing}), clearing...")
        service.spreadsheets().values().clear(
            spreadsheetId=SHEET_ID, range=f"'{title}'!A1:{MAX_ROW_COL}", body={}
        ).execute()
        return existing
    result = service.spreadsheets().batchUpdate(
        spreadsheetId=SHEET_ID,
        body={'requests': [{'addSheet': {'properties': {'title': title}}}]}
    ).execute()
    gid = result['replies'][0]['addSheet']['properties']['sheetId']
    print(f"Created sheet '{title}' (GID {gid})")
    return gid

def extra_sponsor_cols(sponsors):
    """Return flat list of extra sponsor columns beyond the first one."""
    extras = sponsors[1:] if sponsors and len(sponsors) > 1 else []
    cols = []
    for s in extras:
        cols.append(s.get('name', ''))
        cols.append(s.get('state', ''))
        cols.append(s.get('nmls_id', ''))
    # Pad to 3 sponsors' worth of columns (9 cells)
    while len(cols) < EXTRA_COLS * 3:
        cols.append('')
    return cols[:EXTRA_COLS * 3]

def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <verified_json> [--limit N]")
        sys.exit(1)

    src = sys.argv[1]
    limit = 50
    if '--limit' in sys.argv:
        idx = sys.argv.index('--limit')
        if idx + 1 < len(sys.argv):
            limit = int(sys.argv[idx + 1])

    with open(src) as f:
        data = json.load(f)

    verified = data.get('verified', [])
    if not verified:
        print(f"No verified MLOs found in {src}")
        sys.exit(1)

    if limit and limit < len(verified):
        verified = verified[:limit]

    company_name = data.get('target_company', 'Unknown')
    sheet_name = sanitize_sheet_name(company_name)

    print(f"Loaded {len(verified)} verified MLOs from {src}")
    print(f"Company: {company_name}")
    print(f"Sheet tab: '{sheet_name}'")
    print(f"Columns: {len(HEADERS)} (A-{MAX_ROW_COL})")

    creds = load_creds()
    service = build('sheets', 'v4', credentials=creds)

    gid = ensure_sheet(service, sheet_name)

    urls = []
    rows = [HEADERS]
    for v in verified:
        first, last = parse_name(v.get('name', ''))
        main_phone, secondary_phone, additional_phone = clean_phones(v.get('all_phones', ''))
        url = v.get('url', '')
        urls.append(url)
        sponsors = v.get('sponsors', [])
        row = [
            first, last, main_phone, secondary_phone, additional_phone,
            v.get('email', ''), v.get('nmls_id', ''), url if url else '',
            v.get('current_sponsor', ''), v.get('state', ''), v.get('city', ''),
        ]
        row.extend(extra_sponsor_cols(sponsors))
        rows.append(row)

    range_str = f"'{sheet_name}'!A1:{MAX_ROW_COL}{len(rows)}"
    result = service.spreadsheets().values().update(
        spreadsheetId=SHEET_ID, range=range_str,
        body={'values': rows}, valueInputOption='USER_ENTERED'
    ).execute()
    print(f"Wrote {result['updatedRows']} rows ({len(verified)} MLOs + 1 header)")

    # Apply clickable hyperlinks in the URL column
    link_rows = []
    for url in urls:
        if url:
            link_rows.append({
                'values': [{
                    'userEnteredValue': {'stringValue': 'Link'},
                    'textFormatRuns': [{
                        'format': {'link': {'uri': url}}
                    }]
                }]
            })
        else:
            link_rows.append({
                'values': [{'userEnteredValue': {'stringValue': ''}}]
            })

    service.spreadsheets().batchUpdate(
        spreadsheetId=SHEET_ID,
        body={
            'requests': [{
                'updateCells': {
                    'rows': link_rows,
                    'fields': 'userEnteredValue,textFormatRuns',
                    'start': {
                        'sheetId': gid,
                        'rowIndex': 1,
                        'columnIndex': URL_COL
                    }
                }
            }]
        }
    ).execute()
    print(f"Set {len([u for u in urls if u])} clickable hyperlinks")

    print(f"\nFirst 3:")
    for r in rows[1:4]:
        extras = [f' s2={r[11]}' if r[11] else '']
        print(f"  {r[6]:7s} | {r[0]:15s} {r[1]:25s} | {r[2]:15s} | {r[8]}{''.join(extras)}")

if __name__ == '__main__':
    main()
