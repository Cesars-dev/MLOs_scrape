#!/usr/bin/env python3
"""Monitor scrape_state.py tx, import remaining 46 + sync mobiles when done."""
import json, os, sys, time
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SHEET_ID = '1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA'
BASE_DIR = '/home/julio/projects/MLOs_scrape'
TMP_DIR = f'{BASE_DIR}/rate_scrapper/tmp'
JSON_PATH = f'{TMP_DIR}/tx_loan_officers_clean.json'

previous_mtime = None

def get_sheet_service():
    with open('/home/julio/projects/NMLS_lead_gen/oauth_token.json') as f:
        token_data = json.load(f)
    with open(f'{BASE_DIR}/oauth_client.json') as f:
        client_data = json.load(f)['installed']
    creds = Credentials(token=token_data['token'], refresh_token=token_data['refresh_token'],
        token_uri=client_data['token_uri'], client_id=client_data['client_id'],
        client_secret=client_data['client_secret'], scopes=token_data['scopes'])
    return build('sheets', 'v4', credentials=creds)

def is_process_running():
    import subprocess
    r = subprocess.run(['ps', 'aux'], capture_output=True, text=True)
    return 'scrape_state.py tx' in r.stdout

def get_last_row(service):
    r = service.spreadsheets().values().get(
        spreadsheetId=SHEET_ID, range='Officers!A:A'
    ).execute()
    return len(r.get('values', []))

print("Monitoring scrape_state.py tx...")
print(f"Will check every 10 minutes")
print(f"Output file: {JSON_PATH}")
print()

while True:
    running = is_process_running()
    mtime = os.path.getmtime(JSON_PATH) if os.path.exists(JSON_PATH) else 0
    new_data = mtime != previous_mtime
    
    if new_data and previous_mtime is not None:
        print(f"[{time.strftime('%H:%M:%S')}] File updated!")
    
    if not running and previous_mtime is not None and new_data:
        print(f"\n{'='*60}")
        print("PROCESS COMPLETED! Importing remaining officers...")
        print(f"{'='*60}")
        
        # Load enriched data
        with open(JSON_PATH) as f:
            all_officers = json.load(f)
        
        print(f"Total officers in enriched file: {len(all_officers)}")
        
        service = get_sheet_service()
        last_row = get_last_row(service)
        print(f"Current sheet last row: {last_row}")
        
        # Already imported 50 at rows 339-388
        imported_count = 50
        remaining = all_officers[imported_count:]
        
        if remaining:
            print(f"Importing {len(remaining)} new officers starting at row {last_row + 1}...")
            rows = [[o['name'], o['state'], o['nmls_id'], o['phone_office'],
                     o['phone_mobile'], o['email'], o['url']] for o in remaining]
            
            result = service.spreadsheets().values().append(
                spreadsheetId=SHEET_ID,
                range='Officers!A:G',
                body={'values': rows},
                valueInputOption='USER_ENTERED',
                insertDataOption='INSERT_ROWS'
            ).execute()
            print(f"✅ Appended {result['updates']['updatedRows']} rows")
        else:
            print("No remaining officers to import")
        
        # Now update MOBILE numbers for ALL officers in the sheet
        # Texas rows start at 339 (50 already imported), remaining start after
        start_row = 339
        total_rows = len(all_officers)
        
        print(f"\nSyncing mobile numbers for all {total_rows} Texas officers (rows {start_row}-{start_row+total_rows-1})...")
        
        # Build mobile column values
        mobile_values = [[o['phone_mobile']] for o in all_officers]
        end_row = start_row + total_rows - 1
        
        result_m = service.spreadsheets().values().update(
            spreadsheetId=SHEET_ID,
            range=f'Officers!E{start_row}:E{end_row}',
            body={'values': mobile_values},
            valueInputOption='USER_ENTERED'
        ).execute()
        print(f"✅ Synced mobile numbers (E{start_row}:E{end_row}): {result_m['updatedRows']} rows")
        
        # Also sync office phones from enriched data
        office_values = [[o['phone_office']] for o in all_officers]
        result_o = service.spreadsheets().values().update(
            spreadsheetId=SHEET_ID,
            range=f'Officers!D{start_row}:D{end_row}',
            body={'values': office_values},
            valueInputOption='USER_ENTERED'
        ).execute()
        print(f"✅ Synced office phones (D{start_row}:D{end_row}): {result_o['updatedRows']} rows")
        
        print(f"\n{'='*60}")
        print(f"✅ ALL DONE — {total_rows} Texas officers in sheet with phones")
        print(f"{'='*60}")
        sys.exit(0)
    
    if running:
        print(f"[{time.strftime('%H:%M:%S')}] Process running... (file: {os.path.getsize(JSON_PATH) if os.path.exists(JSON_PATH) else 0} bytes)")
    else:
        print(f"[{time.strftime('%H:%M:%S')}] Process not running yet...")
    
    previous_mtime = mtime
    time.sleep(600)  # 10 minutes
