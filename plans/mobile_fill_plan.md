# Fill Missing Mobile Numbers — Plan

## Objective

Scan the **Rate_Mlos** sheet (Officers tab) for rows where `phone_mobile` (column E) is empty, lookup the mobile number from enriched clean JSON files or raw HTML, and update the sheet by matching **NMLS ID** (column C).

---

## Data Sources

### 1. Clean JSON files (profile-enriched, have `phone_mobile`)

| File | State | Officers | Has Mobiles? |
|------|-------|----------|-------------|
| [`tmp/tx_loan_officers_clean.json`](custom_RATE_MLOs_scrapper/tmp/tx_loan_officers_clean.json) | Texas | 96 | ✅ 80 have mobile |
| [`tmp/archive/ak_loan_officers_clean.json`](custom_RATE_MLOs_scrapper/tmp/archive/ak_loan_officers_clean.json) | Alaska | 3 | ❓ (needs check) |
| [`tmp/archive/az_loan_officers_clean.json`](custom_RATE_MLOs_scrapper/tmp/archive/az_loan_officers_clean.json) | Arizona | 31 | ❓ (needs check) |
| [`tmp/archive/fl_loan_officers_clean.json`](custom_RATE_MLOs_scrapper/tmp/archive/fl_loan_officers_clean.json) | Florida | 112 | ❌ Empty — step 3 never ran |
| California, Alabama, Hawaii | — | 190 | ❌ Firecrawl era, no clean files exist |

### 2. Raw city HTML files (phone in HTML, one number per officer)

All `*_raw.json` files in [`tmp/`](custom_RATE_MLOs_scrapper/tmp/) and [`tmp/archive/`](custom_RATE_MLOs_scrapper/tmp/archive/) contain full rendered HTML with officer phone numbers in `<a href="tel:...">` elements.

### 3. City extraction files (intermediate, phones empty)

`*_city_extraction.json` files have names + emails but **phones are always empty** — these are step 2 output before enrichment.

---

## Sheet Layout

| Rows | State | Officers | Source |
|------|-------|----------|--------|
| 2-169 | California | 168 | Firecrawl |
| 170-175 | Alabama | 6 | Firecrawl |
| 176-178 | Alaska | 3 | Firecrawl |
| 179-194 | Hawaii | 16 | Firecrawl |
| 195-225 | Arizona | 31 | Firecrawl |
| 226-337 | Florida | 112 | Step 2 only (no mobiles) |
| 338 | Clay Higgins | 1 | Manual |
| 339-434 | Texas | 96 | Step 3 (80 have mobiles) |
| **Total** | | **434** | |

---

## Step-by-Step Plan

### Step 1: Scan Sheet for Empty Mobile Numbers

- Read column E (phone_mobile) for **all rows** via Google Sheets API
- Identify rows where `phone_mobile == ""` or `None`
- Store: `{row: int, nmls_id: str, name: str}` for each

### Step 2: Lookup in Clean JSON Files

- Load all `*_loan_officers_clean.json` files from:
  - `custom_RATE_MLOs_scrapper/tmp/tx_loan_officers_clean.json`
  - `custom_RATE_MLOs_scrapper/tmp/archive/*_loan_officers_clean.json`
- For each missing NMLS ID, search across all clean files for `phone_mobile`
- Priority order: Texas > Arizona > Alaska > Florida (Florida clean file has empty phones, skip it)
- If entry found with non-empty `phone_mobile`, record mapping: `{nmls_id: phone_mobile}`

### Step 3: Fallback — Extract from Raw HTML

For NMLS IDs still missing after step 2:

- Search all `*_raw.json` city files for the NMLS ID
- Extract phone from the `<a class="lo-info phone">(XXX) XXX-XXXX</a>` element in the surrounding LI block
- Record as mobile phone

### Step 4: Build Mapping JSON

Output format:
```json
{
  "2245840": "(813) 210-0340",
  "1742335": "(727) 512-1772",
  ...
}
```

### Step 5: Update Sheet by NMLS ID

- Read the sheet to get current NMLS ID → row mapping
- For each entry in the mapping JSON:
  - Find the row where column C matches the NMLS ID
  - Update column E (phone_mobile) for that specific row
- This is row-position independent — always matches by NMLS ID

---

## Execution Script

A single Python script `fill_missing_mobiles.py` placed in `custom_RATE_MLOs_scrapper/` that:

1. Connects to Google Sheets
2. Scans all rows for empty mobile + collects NMLS IDs
3. Searches all clean JSON files for matching NMLS IDs with non-empty phone_mobile
4. Falls back to raw HTML scan if needed
5. Creates mapping JSON at `tmp/missing_mobiles_found.json`
6. Updates sheet rows matching by NMLS ID

```python
# Pseudocode:
def main():
    # 1. Scan sheet
    sheet_data = read_sheet()
    missing = [row for row in sheet_data if not row['phone_mobile']]
    
    # 2. Load clean files
    clean_files = find_files('*_loan_officers_clean.json')
    phone_map = {}
    for nmls in missing_nmls:
        for cf in clean_files:
            data = json.load(cf)
            for entry in data:
                if entry['nmls_id'] == nmls and entry.get('phone_mobile'):
                    phone_map[nmls] = entry['phone_mobile']
                    break
    
    # 3. Fallback to raw HTML
    for nmls in still_missing:
        phone = extract_phone_from_raw_html(nmls)
        if phone:
            phone_map[nmls] = phone
    
    # 4. Save mapping
    json.dump(phone_map, 'tmp/missing_mobiles_found.json')
    
    # 5. Update sheet by NMLS ID
    for nmls, mobile in phone_map.items():
        row = find_row_by_nmls(sheet_data, nmls)
        update_cell(row, 'E', mobile)
```

---

## Risk Assessment

| Risk | Mitigation |
|------|-----------|
| Some officers truly have no mobile (only one phone listed) | Leave mobile empty — honest data |
| Wrong phone assigned (same NMLS appears in multiple files) | Match by exact NMLS ID, not by file |
| Rate limit on Google Sheets API | Batch updates (not row-by-row) |
| Large sheets API reads | One batch read of A:E is fine |

---

## File Output

- Mapping JSON: [`custom_RATE_MLOs_scrapper/tmp/missing_mobiles_found.json`](custom_RATE_MLOs_scrapper/tmp/missing_mobiles_found.json)
- Script: [`custom_RATE_MLOs_scrapper/fill_missing_mobiles.py`](custom_RATE_MLOs_scrapper/fill_missing_mobiles.py)
