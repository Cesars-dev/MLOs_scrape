# NMLS MLO Scraper — Architecture

## Goal

Scrape MLO data from [NMLS Consumer Access](https://www.nmlsconsumeraccess.org/) for a target company:
1. Get the company's legal name from NMLS
2. Find all individuals associated with the company via search
3. Enrich each individual (phone, sponsor, employment)
4. Cross-reference sponsor against the target company to identify verified MLOs
5. Export results to Google Sheet

---

## The Stack

| Layer | Technology | Why |
|-------|-----------|-----|
| Browser | **Playwright** (via `apify/playwright-scraper` actor `MpRbnNmVAoj5RC1Ma`) | Full browser rendering, bypasses JS challenges |
| Proxy | **Apify Residential Proxy** (`groups-RESIDENTIAL`) | Bypasses Cloudflare WAF on nmlsconsumeraccess.org |
| CAPTCHA | **Canvas-based extraction + 2Captcha** | BotDetect image extracted via `canvas.toDataURL()`, sent to 2Captcha `ImageToTextTask` ($0.003/solve) |
| Orchestration | **Apify API** (Python `urllib`) | Start async runs, poll for completion, download dataset items |
| Data passing | **`customData`** (NOT `pageFunctionInput`) | Actor's `customData` field maps to `context.customData` in the page function |
| Google Sheets | **google-api-python-client** | OAuth2 with refresh token, auto-refreshes |

---

## Pipeline Overview

```
                          ┌────────────────────┐
                          │  Company NMLS ID    │
                          └────────┬───────────┘
                                   │
                                   ▼
                    ┌──────────────────────────────┐
                    │  1. Company Info             │
                    │  page_function_company_info  │
                    │  → legal name                │
                    └──────────────┬───────────────┘
                                   │
                                   ▼
                    ┌──────────────────────────────┐
                    │  2. Company → MLO List       │
                    │  page_function_company_mlos  │
                    │  → 57 MLOs (name, nmls_id)   │
                    └──────────────┬───────────────┘
                                   │
                                   ▼
                    ┌──────────────────────────────┐
                    │  3. Batch Individual Enrich  │
                    │  page_function_batch_indiv   │
                    │  → phone, sponsor, employ.   │
                    └──────────────┬───────────────┘
                                   │
                                   ▼
                    ┌──────────────────────────────┐
                    │  4. Export Verified          │
                    │  export_verified.py           │
                    │  → 45 verified / 12 unmatched │
                    └──────────────┬───────────────┘
                                   │
                                   ▼
                    ┌──────────────────────────────┐
                    │  5. Push to Google Sheet     │
                    │  push_to_sheet.py             │
                    │  → Approved_MLOs → MLOs tab  │
                    └──────────────────────────────┘
```

---

## Step 1: Company Info → Legal Name

**File:** `page_function_company_info.js`

Navigates to the search results page, finds the result with `COMPANY/{companyId}` in the onclick handler, and extracts the link text as the legal name. Used for cross-referencing MLO sponsors.

**Output:** `{ nmls_id: "1020884", legal_name: "i3 Lending Inc." }`

---

## Step 2: Company → MLO List

**File:** `page_function_company_mlos.js`

The NMLS company detail page does NOT list sponsored MLOs. The search page (`Home.aspx/SubSearch?searchText={companyId}`) returns all entities matching the query. Individual results are identified by `INDIVIDUAL/{nmlsId}` in their `onclick` handler.

### Flow

```
1. Navigate to nmlsconsumeraccess.org (warm up)
2. Solve CAPTCHA if present (canvas → 2Captcha, 3 retries)
3. Navigate to Home.aspx/SubSearch?searchText={companyId}
4. Wait for AJAX results (~8-10s, JS-rendered)
5. Parse onclick="...INDIVIDUAL/{nmlsId}..." → extract name + NMLS ID
6. Click NEXT to traverse pagination (human-like mouse)
7. Deduplicate by NMLS ID across all pages
```

**Output:** `{ total_mlos: 57, mlos: [{ name, nmls_id, url }] }`

---

## Step 3: Batch Individual Enrichment

**File:** `page_function_batch_individual.js`  
**Runner:** `run_batch_individual.py`

All 57 MLOs enriched in a **single** Apify actor run. Uses the async API to bypass the 300s sync endpoint limit.

### Flow

```
1. Warm up on main page (single CAPTCHA)
2. For each MLO:
   a. Navigate to EntityDetails.aspx/INDIVIDUAL/{nmlsId}
   b. Solve CAPTCHA if present
   c. Wait for JS rendering, scroll to bottom
   d. Verify "NMLS ID:" text is present (retry once)
   e. Extract via textContent + regex:
      - Name: line before "NMLS ID:" label
      - Phone: regex /(\d{3})...(\d{3})...(\d{4})/ → format as (XXX) XXX-XXXX
      - Email: regex /[\w.+-]+@[\w-]+\.\w+/
      - Sponsor: parse employment table after "Financial Services" header
      - Authorized company: "Authorized to Represent" section
      - Employment: all current entries (to = "Present")
3. Return combined payload with results[]
```

### Phone Normalization

NMLS displays raw numbers like `"16024511149"`. The regex handles all formats:
```javascript
var matches = text.match(/(?:1[-.\s]?)?\(?(\d{3})\)?[-.\s]?(\d{3})[-.\s]?(\d{4})/g);
var raw = match.replace(/[^0-9]/g, '').slice(-10);  // last 10 digits
var formatted = '(' + raw.slice(0,3) + ') ' + raw.slice(3,6) + '-' + raw.slice(6);
```

### Employment Parsing

After `Financial Services` header, non-empty lines are read as:
`from → to → employer → position → city → state → zip → isFinServ`

Stops at: "Office Locations", "State Licenses", "Regulatory Actions", etc.
Current sponsor = last entry with `to=Present` and `isFinServ=Yes`.

### Performance

- 57 MLOs in 13.2 min (~15s per MLO)
- ~$0.017 total (single actor run, residential proxy)
- 0 errors in verified run

---

## Step 4: Export Verified (Sponsor Cross-Reference)

**File:** `export_verified.py`

Filters the batch enrichment results to extract MLOs whose `current_sponsor` matches the target company. Uses normalized matching (case-insensitive, remove spaces/punctuation) to handle variations like "I3 Lending Inc", "i3 Lending, Inc.", "i 3 Lending Inc." etc.

**Output:** JSON + CSV to `runs/individual/`

---

## Step 5: Push to Google Sheet

**File:** `push_to_sheet.py`

Writes verified MLOs to the **Approved_MLOs** spreadsheet → `MLOs` tab. Columns:

| Column | Source |
|--------|--------|
| First name | First word of `name`, title-cased |
| Last name | Rest of `name`, title-cased |
| Main phone | First phone number |
| Secondary phone | Second phone (if exists) |
| Additional phone | Third phone (if exists) |
| Email | From NMLS page (usually empty) |
| NMLS ID | Scraped identifier |
| NMLS URL | Clickable hyperlink to NMLS profile |
| Company | `current_sponsor` value |
| State | From current employment entry |
| City | From current employment entry |

URLs are set as clickable hyperlinks via the `batchUpdate` API with `textFormatRuns.link`, which is locale-independent (unlike `=HYPERLINK()` formulas which break in `es_ES` locale sheets).

---

## CAPTCHA Solver

Shared across all page functions:

| Aspect | Detail |
|--------|--------|
| Extraction | `canvas.drawImage()` + `toDataURL('image/png')` — screenshots produce blank images |
| Service | 2Captcha `ImageToTextTask` with `case: true` |
| Polling | `getTaskResult` every 5s for up to 60 iterations (300s) |
| Typing | Character-by-character with 30-120ms random delay |
| Click | Arc mouse paths with random offsets and timing |
| Cost | ~$0.003/solve ($2.82 balance ≈ 940 solves) |

---

## Apify Actor Configuration

**Actor:** `apify/playwright-scraper` (public ID `MpRbnNmVAoj5RC1Ma`)

| Field | Value | Why |
|-------|-------|-----|
| `startUrls` | One URL (initial page, function navigates from there) | Required by actor |
| `customData` | `{ mlos, twocaptchaApiKey, company_id }` | Passed to page function as `context.customData` |
| `proxyConfiguration` | `{ useApifyProxy: true, apifyProxyGroups: ["RESIDENTIAL"] }` | Residential IPs bypass Cloudflare |
| `pageFunctionTimeoutSecs` | 1800 (30 min) | 57 MLOs × ~20s each |
| `pageLoadTimeoutSecs` | 120 | NMLS pages are slow |
| `waitUntil` | `"domcontentloaded"` | `"networkidle"` hangs on NMLS |

**Sync vs Async:** The sync endpoint (`run-sync-get-dataset-items`) has a 300s hard limit — too short for 57 MLOs. The batch runner uses the **async** API (`POST /v2/acts/{id}/runs`), polls for completion, then fetches dataset items.

---

## Output Directory Structure

```
custom_playwright_scraper/
  Companies/              ← Final verified company output files
    i3_Lending_Inc_2005.json
  runs/
    company_info/         ← Company legal name results
    company_mlos/         ← Company search → MLO list
    individual/           ← Batch enrichment + verified exports (JSON + CSV)
  tmp/
    archive/              ← Historical runs and debug outputs
    <active result files>
```

---

## Google Sheet

| Sheet | ID | URL | Tab |
|-------|----|-----|-----|
| **Approved_MLOs** | `13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY` | [Open](https://docs.google.com/spreadsheets/d/13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY) | `MLOs` |

**Auth:** OAuth token at `/home/julio/projects/NMLS_lead_gen/oauth_token.json` with client config at `/home/julio/projects/MLOs_scrape/oauth_client.json`. Auto-refreshes via refresh token.

---

## Known False Positives

The NMLS search returns individuals whose records contain the search term anywhere — not just those currently sponsored by the target company. Example: `Maverick Austin Gamez` (#2108081) appeared in search results for i3 Lending (#1020884) but his current sponsor is `Inline Financial Corporation`.

### Mitigation

The `export_verified.py` script cross-references each MLO's `current_sponsor` against the target company name using case/punctuation/space normalization. For i3 Lending Inc., this correctly identified 45 true positives out of 57 candidates.

---

## Pitfalls Encountered

| Issue | Resolution |
|-------|-----------|
| `fetch(imgSrc)` gives corrupted CAPTCHA | Switched to canvas `drawImage` + `toDataURL` |
| `element.screenshot()` produces blank CAPTCHA | Same — canvas only |
| `pageFunctionInput` doesn't pass data | Use `customData` → `context.customData` |
| Company page has no "Sponsored Individuals" table | Use search page (`Home.aspx/SubSearch`) instead |
| Search results AJAX-loaded, not in initial HTML | Wait 8-10s for JS render |
| Pagination links use JS events, not URL params | Use Playwright locator click with human behavior |
| Phone numbers as raw "16024511149" (no delimiters) | Regex + strip non-digits + take last 10 |
| Employment table has non-breaking spaces (`\u00a0`) | Replace with regular space before parsing |
| `networkidle` hangs on NMLS pages | Use `domcontentloaded` |
| Sync endpoint hard 300s timeout | Use async API for batch runs |
| 402/403 billing errors from parallel runs | Single actor run for all MLOs |
| `=HYPERLINK()` breaks in `es_ES` locale sheets | Use `batchUpdate` with `textFormatRuns.link` |
| Top-level `const` causes SyntaxError | All code inside `async function pageFunction()` |
| Apify proxy not accessible outside Apify infra | Run actor only (not local) |

---

## Key Files

| File | Purpose |
|------|---------|
| `page_function_company_info.js` | Company → legal name |
| `page_function_company_mlos.js` | Company → MLO list (57 results) |
| `page_function_individual.js` | Single MLO enrichment |
| `page_function_batch_individual.js` | Batch enrichment (all MLOs in one run) |
| `run_company_test.py` | Single-run Python runner |
| `run_batch_individual.py` | Async batch runner |
| `export_verified.py` | Sponsor cross-reference + JSON/CSV export |
| `push_to_sheet.py` | Push to Google Sheet |
| `Companies/` | Final verified output per company |
| `runs/` | Organized successful runs by type |
| `tmp/` | Working output directory |
| `tmp/archive/` | Historical runs |
