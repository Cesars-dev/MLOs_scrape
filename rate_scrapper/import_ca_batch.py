#!/usr/bin/env python3
"""Import rate.com scraped data to Google Sheet (Rate_Mlos).

Can be used as a library function or CLI script.

CLI Usage:
    python3 import_ca_batch.py <json_file> [<start> <end>]

Library Usage:
    from import_ca_batch import import_to_sheet
    import_to_sheet(officers)
"""

import json
import os
import sys
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SHEET_ID = '1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA'
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OAUTH_TOKEN = '/home/julio/projects/NMLS_lead_gen/oauth_token.json'
OAUTH_CLIENT = os.path.join(BASE_DIR, 'oauth_client.json')


def import_to_sheet(officers, sheet_id=SHEET_ID):
    """Append officers to Google Sheet. Returns count of rows appended."""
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

    service = build('sheets', 'v4', credentials=creds)

    rows = [[o['name'], o['state'], o['nmls_id'], o['phone_office'],
             o['phone_mobile'], o['email'], o['url']] for o in officers]

    result = service.spreadsheets().values().append(
        spreadsheetId=sheet_id,
        range='Officers!A:G',
        body={'values': rows},
        valueInputOption='USER_ENTERED',
        insertDataOption='INSERT_ROWS'
    ).execute()

    count = result['updates']['updatedRows']
    print(f"Appended {count} rows")
    return count


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python3 import_ca_batch.py <json_file> [<start_index> <end_index>]")
        sys.exit(1)

    file_path = sys.argv[1]
    if not file_path.startswith('/'):
        file_path = os.path.join(BASE_DIR, file_path)

    with open(file_path) as f:
        data = json.load(f)

    if len(sys.argv) >= 4:
        start, end = int(sys.argv[2]), int(sys.argv[3])
        officers = data[start:end]
    else:
        officers = data[:]

    import_to_sheet(officers)
