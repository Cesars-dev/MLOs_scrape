# Mobile Fill Execution Plan

## Summary

Create and run `custom_RATE_MLOs_scrapper/fill_missing_mobiles.py` to fill empty `phone_mobile` cells in the Rate_Mlos Google Sheet by:
1. Reading the sheet for empty mobiles + NMLS IDs
2. Looking up phones from existing clean JSON files (TX, AZ, AK)
3. Falling back to raw HTML city files for remaining unfound phones
4. Updating the sheet in batch

## Sheet Reference

- **Sheet ID:** `1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA`
- **Tab:** `Officers` (gid=176349378)
- **Columns:** A=name, B=state, C=nmls_id, D=phone_office, **E=phone_mobile**, F=email, G=url
- **Total rows:** 434 (rows 2-434, header in row 1)

## Data Sources

| File | Path |
|------|------|
| TX clean | `custom_RATE_MLOs_scrapper/tmp/tx_loan_officers_clean.json` |
| AZ clean | `custom_RATE_MLOs_scrapper/tmp/archive/az_loan_officers_clean.json` |
| AK clean | `custom_RATE_MLOs_scrapper/tmp/archive/ak_loan_officers_clean.json` |
| TX raw | `custom_RATE_MLOs_scrapper/tmp/tx_*_raw.json` (15 files) |
| AZ raw | `custom_RATE_MLOs_scrapper/tmp/archive/az_*_raw.json` (2 files) |
| AK raw | `custom_RATE_MLOs_scrapper/tmp/archive/ak_*_raw.json` (1 file) |
| FL raw | `custom_RATE_MLOs_scrapper/tmp/archive/fl_*_raw.json` (16 files — fallback only) |

## Implementation Steps

### Step 1: Google Auth
Reuse pattern from `import_ca_batch.py` — uses `oauth_client.json` + `/home/julio/projects/NMLS_lead_gen/oauth_token.json`

### Step 2: Read Sheet
- GET `Officers!A:G` to get all rows
- Track which rows have `phone_mobile == ""` and build `{row: int, nmls_id: str}` dict

### Step 3: Clean JSON Lookup
- Load TX, AZ, AK clean files into memory
- For each missing NMLS ID, search all clean files for matching `nmls_id` with non-empty `phone_mobile`
- Build `phone_map[nmls_id] = phone_mobile`

### Step 4: Raw HTML Fallback
For NMLS IDs still missing after clean lookup:
- Scan TX, AZ, AK raw files
- Search HTML for NMLS ID text
- Extract phone from `<a class="lo-info phone">(XXX) XXX-XXXX</a>` in the same officer's LI block
- Also scan FL raw files as additional fallback

### Step 5: Save & Update
- Save `phone_map` to `custom_RATE_MLOs_scrapper/tmp/missing_mobiles_found.json`
- Batch update sheet cells using Google Sheets API `values().update()` for each found phone

### Step 6: Report
Print summary: X phones found from clean files, Y from raw HTML, Z still missing (CA/AL/HI have no local sources)

## Edge Cases
- Some officers truly have only one phone (office) listed — leave mobile empty
- Raw HTML pages list office phone, not mobile — we accept this as the best available data
- NMLS IDs are strings, compare exactly
