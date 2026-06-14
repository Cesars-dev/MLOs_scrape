# NMLS MLO Scraper — Pipeline Reference

Scrapes MLO data from NMLS Consumer Access via a 7-step pipeline: company legal name → MLO list → batch enrichment → false positive identification → export clean list → push to Google Sheet. All orchestrated from Python via the Apify API.

---

## Pipeline Overview

```
1. COMPANY INFO ──→ page_function_company_info.js ──→ legal name saved to tmp/
2. MLO SEARCH  ──→ page_function_company_mlos.js  ──→ all individuals saved to tmp/
3. ENRICHMENT  ──→ page_function_batch_individual.js ──→ phone, sponsor, employment saved to tmp/
4. VALIDATION  ──→ export_verified.py ──→ cross-reference sponsor vs company legal name
5. SAVE TO TMP ──→ all raw/intermediate files stored in tmp/ during each step
6. EXPORT      ──→ clean verified MLO list written to Companies/<company>.json
7. SHEET PUSH  ──→ push_to_sheet.py ──→ writes to Approved_MLOs → MLOs tab
```

### Step 1 — Company Info

Get the company's legal name from NMLS by searching its NMLS ID. The search result page contains a link for `COMPANY/{id}` — the link text is the legal name. This is used later to cross-reference MLO sponsors and identify false positives.

```bash
python3 run_company_test.py 1020884 \
  --func page_function_company_info.js --label company_info
```

**Output:** `tmp/company_info_{id}_{timestamp}.json` → `{ nmls_id, legal_name }`

### Step 2 — MLO Search

Search NMLS for the company ID to find all associated individuals. The search page (`Home.aspx/SubSearch?searchText={companyId}`) returns all entities matching the query. Individual results are identified by `INDIVIDUAL/{nmlsId}` in their `onclick` handler. Paginated results are traversed by clicking NEXT.

```bash
python3 run_company_test.py 1020884 \
  --func page_function_company_mlos.js --label company_verify
```

**Output:** `tmp/company_verify_{id}_{timestamp}.json` → `{ total_mlos, mlos: [{ name, nmls_id, url }] }`

### Step 3 — Enrichment

Enrich all MLOs from the search results in batches of 10 per Apify actor run. Visits each MLO's individual NMLS page and extracts: name, phone(s), email, current sponsor, authorized_entities (target company + NMLS ID), and current employment history. Uses the async API to bypass the 300s sync endpoint limit. Expect ~15-20s per MLO.

```bash
# Batch of 10 (recommended batch size for reliability)
python3 run_batch_individual_batched.py tmp/company_verify_1020884_*.json --batch-size 10

# Or single batch (all MLOs in one run)
python3 run_batch_individual.py tmp/company_verify_1020884_*.json
```

**Output:** `tmp/batch_individual_{id}_{timestamp}.json` → `{ total_mlos, successes, results: [{ nmls_id, name, phones, current_sponsor, authorized_entities, employment }] }`

The individual page (`EntityDetails.aspx/INDIVIDUAL/{nmlsId}`) is parsed via textContent + regex:
- **Name** — line before "NMLS ID:" label
- **Phone** — regex `/(\d{3})...(\d{3})...(\d{4})/g`, strip non-digits, take last 10, format as `(XXX) XXX-XXXX`. Handles raw formats like `16024511149`.
- **Email** — regex `/[\w.+-]+@[\w-]+\.\w+/`
- **Sponsor** — parse employment table after "Financial Services" header. Sequential fields: from → to → employer → position → city → state → zip → isFinServ. Current sponsor = last entry where to=Present and isFinServ=Yes.
- **Employment** — all current (to=Present) Financial Services entries, filtered to current only.
- **Authorized entities** — two-source extraction: (1) exact "Authorized to Represent" heading match with structured `Company:`/`NMLS ID:` parsing, (2) direct NMLS ID text scan of raw page for target company ID — both always run, results deduped by NMLS ID.

### Step 4 — Validation (False Positive Identification)

Filter the enrichment results to find MLOs whose `current_sponsor` actually matches the target company name. Uses normalized matching (case-insensitive, strip spaces/punctuation) to handle variations like "I3 Lending Inc", "i3 Lending, Inc.", "i 3 Lending Inc." etc. MLOs whose sponsor doesn't match are flagged as false positives.

Also cross-references `authorized_entities[]` from the enriched data (populated by the two-source parser) to catch MLOs authorized to represent the target company even if their employment sponsor field shows a different employer.

```bash
# Default target: i3 Lending Inc.
python3 export_verified.py tmp/batch_individual_1020884_*.json

# Custom target company:
python3 export_verified.py tmp/batch_individual_*.json --target "Your Company Name"
```

### Step 5 — Save to tmp

All intermediate and raw output files are saved to `tmp/` with timestamps during each step. This includes the company info, full MLO search results, raw enrichment output, and archive of historical runs.

### Step 6 — Export Clean List

The validated/verified MLO list is exported to the `Companies/` folder as a JSON file with a clean, self-contained structure: company name + timestamp (e.g. `i3_Lending_Inc_2005.json`). Contains verified MLOs with name, phone, email, NMLS ID, NMLS URL, sponsor, state, and city.

```bash
# Done automatically by export_verified.py — output goes to Companies/
# export_verified.py also produces CSV in runs/individual/
```

### Step 7 — Google Sheet Push

Import the verified MLO list into the **Approved_MLOs** spreadsheet. Columns: First name, Last name, Main phone, Secondary phone, Additional phone, Email, NMLS ID, NMLS URL (clickable hyperlink), Company, State, City. Names are title-cased ("ANTHONY LLOYD JENKINS" → "Anthony Lloyd Jenkins"). URLs are set as clickable hyperlinks via the batchUpdate API (locale-independent, unlike `=HYPERLINK()` formulas).

```bash
python3 push_to_sheet.py Companies/i3_Lending_Inc_2005.json
```

---

## Quick Start (Full Pipeline)

```bash
cd /home/julio/projects/MLOs_scrape

# Step 1: Get company legal name
python3 custom_playwright_scraper/run_company_test.py 1020884 \
  --func page_function_company_info.js --label company_info

# Step 2: Search for all MLOs
python3 custom_playwright_scraper/run_company_test.py 1020884 \
  --func page_function_company_mlos.js --label company_verify

# Step 3: Enrich all MLOs in batches of 10
python3 custom_playwright_scraper/run_batch_individual_batched.py \
  custom_playwright_scraper/tmp/company_verify_1020884_*.json \
  --batch-size 10

# Step 4: Validate sponsors against company name
python3 custom_playwright_scraper/export_verified.py \
  custom_playwright_scraper/tmp/batch_individual_1020884_*.json

# Step 7: Push to Google Sheet
python3 custom_playwright_scraper/push_to_sheet.py \
  custom_playwright_scraper/Companies/i3_Lending_Inc_2005.json
```

---

## Prerequisites

- **Python 3**
- **Apify API token** — set as env var `APIFY_TOKEN`, or edit defaults in Python scripts
- **2Captcha API key** — set as env var `TWOCAPTCHA_KEY`, or edit defaults in Python scripts
- **Google Sheets API** — `pip install google-api-python-client google-auth-oauthlib` (for step 7 only)
- **Working directory** — all commands run from `/home/julio/projects/MLOs_scrape`

### Credentials

| Resource | Default value |
|----------|---------------|
| Apify Token | `$APIFY_TOKEN` (value in `.env`) |
| 2Captcha Key | `$TWOCAPTCHA_KEY` (value in `.env`) |
| Actor ID | `MpRbnNmVAoj5RC1Ma` (public `apify/playwright-scraper`) |

Additional Apify tokens (switch if billing exhausted):
```bash
export APIFY_TOKEN="$APIFY_TOKEN_3"
export APIFY_TOKEN="$APIFY_TOKEN_4"
export APIFY_TOKEN="$APIFY_TOKEN"
export APIFY_TOKEN="$APIFY_TOKEN_5"
```

---

## Output Directory Structure

```
custom_playwright_scraper/
  Companies/              ← Final verified output per company (step 6)
    i3_Lending_Inc_2005.json
  runs/
    company_info/         ← Company legal name results (step 1)
    company_mlos/         ← Company search → MLO list (step 2)
    individual/           ← Batch enrichment + verified exports (step 4)
  tmp/
    archive/              ← Historical runs and debug outputs
    <active result files> ← All intermediate files (steps 1-3, 5)
```

---

## Reference: Page Functions

| File | Used In | What it does |
|------|---------|-------------|
| `page_function_company_info.js` | Step 1 | Navigates to search results, finds `COMPANY/{id}` onclick, extracts legal name |
| `page_function_company_mlos.js` | Step 2 | Searches by company ID, paginates, extracts all individuals with name + NMLS ID + URL |
| `page_function_individual.js` | — | Single MLO enrichment (used for testing; Step 3 uses the batch version; includes two-source authorized entity parser) |
| `page_function_batch_individual.js` | Step 3 | Loops through all MLOs in one run, extracts phone/sponsor/employment/authorized entities via two-source parser |

All page functions share the same structure: warm up on main page → solve CAPTCHA → navigate to target page → solve CAPTCHA → extract via DOM/textContent → return JSON.

---

## Reference: Python Scripts

| Script | Used In | What it does |
|--------|---------|-------------|
| `run_company_test.py` | Steps 1-2 | Sync runner: reads a `.js` file, sends to Apify sync API, saves result to `tmp/` |
| `run_batch_individual.py` | Step 3 | Async runner: sends all MLOs in one payload to Apify async API, polls for completion, saves to `tmp/` |
| `run_batch_individual_batched.py` | Step 3 | Same as above but splits MLOs into configurable batches (default 10) for reliability |
| `export_verified.py` | Steps 4, 6 | Cross-references sponsors against target company name, outputs verified JSON + CSV |
| `push_to_sheet.py` | Step 7 | Writes verified MLOs to Google Sheet with hyperlinked URLs and title-cased names |

---

## CAPTCHA Solver

All page functions share the same BotDetect CAPTCHA solving mechanism:

| Aspect | Detail |
|--------|--------|
| Extraction | `canvas.drawImage()` + `toDataURL('image/png')` — screenshots produce blank images |
| Service | 2Captcha `ImageToTextTask` with `case: true` |
| Polling | `getTaskResult` every 5s for up to 60 iterations (300s) |
| Typing | Character-by-character with 30-120ms random delay |
| Click | Arc mouse paths with random offsets and timing |
| Cost | ~$0.003/solve |

---

## Google Sheets

| Sheet | ID | URL | Tab |
|-------|----|-----|-----|
| **Approved_MLOs** | `13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY` | [Open](https://docs.google.com/spreadsheets/d/13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY) | `MLOs` |

### Auth

OAuth token at `/home/julio/projects/NMLS_lead_gen/oauth_token.json` with client config at `/home/julio/projects/MLOs_scrape/oauth_client.json`. Auto-refreshes via refresh token.

```python
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import json

SHEET_ID = '13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY'

with open('/home/julio/projects/NMLS_lead_gen/oauth_token.json') as f:
    token_data = json.load(f)
with open('/home/julio/projects/MLOs_scrape/oauth_client.json') as f:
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
```

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|-------------|-----|
| `HTTP 408` after 300s | Sync endpoint timeout | Use async runner (`run_batch_individual.py`) instead |
| `HTTP 402` / billing limit | Apify account out of quota | Switch token: `export APIFY_TOKEN="apify_api_...key..."` |
| `Page content not loaded` | CAPTCHA solve timed out | Retry — CAPTCHA is inconsistent |
| `HTTP 400` / proxy required | Missing `proxyConfiguration` | Already set in runners; check if payload modified |
| Empty `mlos[]` | Search page didn't load | Usually CAPTCHA issue; retry |
| Empty `authorized_entities[]` | Broad heading search matched wrong section | Fixed — now uses exact `"authorized to represent"` match + unconditional NMLS ID text scan |
| `#ERROR!` on URL column | Sheet locale incompatible with formula | Script now uses batchUpdate (locale-independent) |

---

## Current Status

| Item | Status |
|------|--------|
| Pipeline 1: Company → MLO list | ✅ 57 results for #1020884 |
| Pipeline 2: Individual → phone/sponsor | ✅ Verified for #2108081 |
| Pipeline 3: Batch individual (single-run) | ✅ 57/57 enriched in 13.2 min, two-source authorized entity parser |
| Pipeline 4: Export verified (CSV+JSON) | ✅ 45 verified for i3 Lending |
| Pipeline 5: Google Sheet push | ✅ 45 rows written to Approved_MLOs |
| Cross-reference sponsor vs company | ✅ `export_verified.py` handles variant matching |
| Rate limiting / session reuse | 📝 Future |

---

## Verified Run (i3 Lending Inc. #1020884)

| Metric | Value |
|--------|-------|
| Company legal name | i3 Lending Inc. |
| Total MLOs from search | 57 |
| True positives (sponsor matches) | 45 |
| False positives (other sponsors) | 11 |
| No sponsor found | 1 |
| Batch enrichment time | 13.2 min |
| Errors | 0 |
