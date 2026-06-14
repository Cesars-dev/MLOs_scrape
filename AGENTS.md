# MLO Scraper Project — Agent Guide

Three pipelines for scraping mortgage loan officer (MLO) data. This file is the top-level reference for AI agents to understand the project structure and execute tasks.

---

## Project Structure

```
MLOs_scrape/
├── AGENTS.md                                   ← THIS FILE: top-level agent guide
├── README.md                                   ← Root README
│
├── rate_scrapper/             ← ★ PRIMARY: local HTTP scraper for rate.com
│   ├── local_scraper.py                        ← HTTP fetcher (urllib), rate limiting, retries
│   ├── scrape_state.py                         ← 3-step state scraper with regex parsers
│   ├── pipeline.py                             ← Full automation (scrape → enrich → sheet → archive)
│   ├── import_ca_batch.py                      ← Google Sheet push
│   ├── db.py                                   ← SQLite state tracking
│   ├── FORK_GUIDE.md                           ← How to replicate this for any server-rendered site
│   ├── IMPORTS.md                              ← Import tracker
│   ├── retry_phones.py                         ← Retry failed phone extractions
│   ├── fill_missing_mobiles.py                 ← Backfill missing mobile numbers
│   ├── monitor_tx.py                           ← Monitor ongoing scrapes
│   ├── get_states.py                           ← List all US state codes
│   └── tmp/                                    ← Clean JSON outputs per state + archive/
│
├── custom_playwright_scraper/                  ← NMLS pipeline (Playwright + 2Captcha)
│   ├── README.md                               ← NMLS pipeline full reference
│   ├── ARCHITECTURE.md                         ← NMLS deep architecture & pitfalls
│   ├── page_function_*.js                      ← Apify actor page functions
│   ├── run_company_test.py                     ← Single-run Apify runner
│   ├── run_batch_individual.py                 ← Batch async runner
│   ├── export_verified.py                      ← Sponsor cross-reference + export
│   ├── push_to_sheet.py                        ← Google Sheet push
│   ├── Companies/                              ← Final verified output per company
│   ├── runs/                                   ← Organized successful results
│   └── tmp/                                    ← Working directory + archive/
│
├── oauth_client.json                           ← Google OAuth client config
├── apify_key_rotation/                         ← Standalone Apify key rotation engine
├── _archive/                                   ← Archived old pipelines
├── exportable_actor/                           ← Old Apify actor export
├── firecrawl_mcp_config.md                     ← Firecrawl MCP server config (deprecated)
├── playwright_MLOs/                            ← Old Playwright experiments
├── Play_wright tests/                          ← Old Playwright tests
└── .env                                        ← Environment variables
```

---

## ★ Primary: Rate.com Local HTTP Scraper

**Path:** `rate_scrapper/`
**TL;DR:** rate.com is server-rendered HTML. No JS, no CAPTCHA, no proxies, no API costs. Uses `urllib` with polite rate limiting.

### Quick Start
```bash
cd /home/julio/projects/MLOs_scrape/rate_scrapper

# Full automated pipeline (scrape → enrich → sheet import → archive)
python3 pipeline.py <STATE_CODE>

# Or step-by-step
python3 scrape_state.py <STATE_CODE>             # Full 3-step scrape
python3 scrape_state.py <STATE_CODE> --dry-run   # Dry run
python3 scrape_state.py <STATE_CODE> --skip-enrich  # Skip profile enrichment
```

### Completed States
| State | Code | Officers | Coverage | Notes |
|-------|------|----------|----------|-------|
| Illinois | `il` | 365 | 100% email/office/mobile | fully enriched |
| New Jersey | `nj` | 123 | 100% email/office/mobile | fully enriched |
| Florida | `fl` | 112 | 100% email/office/mobile | fully enriched |
| Texas | `tx` | 96 | 100% email/office/mobile | fully enriched |
| Massachusetts | `ma` | 62 | 100% email/office/mobile | Batch A |
| North Carolina | `nc` | 56 | 100% email/office/mobile | Batch A |
| Colorado | `co` | 47 | 100% email/office/mobile | Batch A |
| Pennsylvania | `pa` | 45 | 100% email/office/mobile | Batch A |
| Washington | `wa` | 40 | 100% email/office/mobile | fully enriched |
| Arizona | `az` | 32 | 100% email/office/mobile | fully enriched |
| Nevada | `nv` | 25 | 100% email/office/mobile | fully enriched |
| Alaska | `ak` | 3 | 100% email/office/mobile | fully enriched |
| California | `ca` | 168 | ❌ lost | needs re-scrape |
| Hawaii | `hi` | 16 | ❌ lost | needs re-scrape |
| Alabama | `al` | 6 | ❌ lost | needs re-scrape |
| **Total** | | **1196** | **12 of 15 present (1006 with clean JSON)** | `states.db` tracks all 50+DC |

**Database:** `states.db` — local SQLite tracking scraped states. View with:
```bash
python3 -c "import sqlite3; conn=sqlite3.connect('rate_scrapper/states.db'); [print(r) for r in conn.execute('SELECT state_code,state_name,total_officers,clean_json FROM scraped_states ORDER BY total_officers DESC')]"
```

### Rate Limiting
- **10s** between every request
- **60s big pause** every 50 requests
- **3 retries** with exponential backoff on 429/5xx/timeout

### Sheet: Rate_Mlos
- **Sheet ID:** `1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA`
- **Tab:** `Officers` (gid=176349378)
- **Headers:** `name | state | nmls_id | phone_office | phone_mobile | email | url`

### Key Files

| File | Purpose |
|------|---------|
| `local_scraper.py` | HTTP fetcher with rate limiting, retries, big pauses |
| `scrape_state.py` | 3-step regex-based state scraper |
| `pipeline.py` | Full automation with SQLite tracking, checkpoints, heartbeat, auto-import |
| `import_ca_batch.py` | Google Sheet import |
| `FORK_GUIDE.md` | How to replicate this approach for any server-rendered site |
| `db.py` | SQLite state tracking (legacy pipeline.db) |
| `setup_db.py` | Fresh states.db initializer + clean JSON consolidation |
| `states.db` | Simple SQLite DB tracking all scraped states |
| `retry_phones.py` | Retry failed phone extractions |

---

## NMLS Consumer Access (Playwright + 2Captcha)

**Path:** `custom_playwright_scraper/`
**Purpose:** Scrape MLOs for a specific company from nmlsconsumeraccess.org (requires BotDetect CAPTCHA solving)

### 7-Step Pipeline

**README:** `custom_playwright_scraper/README.md`
**ARCHITECTURE:** `custom_playwright_scraper/ARCHITECTURE.md`
**Purpose:** Scrape MLOs for a specific company from nmlsconsumeraccess.org

### 7-Step Pipeline

1. **Company Info** — get legal name from company NMLS ID
2. **MLO Search** — find all individuals associated with the company
3. **Enrichment** — extract phone, sponsor, employment, authorized entities for each MLO (single actor run)
4. **Validation** — cross-reference sponsor vs company name, flag false positives
5. **Save to tmp** — all intermediate files timestamped in `tmp/`
6. **Export** — clean verified list written to `Companies/`
7. **Sheet Push** — import to Google Sheet

### Key Scripts

| Script | Purpose | Step |
|--------|---------|------|
| `run_company_test.py` | Single Apify actor run (sync) | 1, 2 |
| `run_batch_individual.py` | Batch enrichment (async, no 300s limit) | 3 |
| `run_batch_individual_batched.py` | Batch enrichment in configurable batches (default 10) | 3 |
| `export_verified.py` | Sponsor cross-reference + JSON/CSV export | 4, 6 |
| `push_to_sheet.py` | Write to Google Sheet | 7 |

### Page Functions

| File | Step | What it does |
|------|------|-------------|
| `page_function_company_info.js` | 1 | Extracts legal name from company search result |
| `page_function_company_mlos.js` | 2 | Searches + paginates, extracts all individuals |
| `page_function_batch_individual.js` | 3 | Loops all MLOs in one run, extracts phone/sponsor/authorized entities via two-source parser |

### Outputs

| Directory | Contents |
|-----------|----------|
| `Companies/` | Final verified JSON per company (e.g. `i3_Lending_Inc_2005.json`) |
| `runs/company_info/` | Company legal name results |
| `runs/company_mlos/` | Full MLO search results |
| `runs/individual/` | Batch enrichment + verified exports (JSON + CSV) |
| `tmp/` | All intermediate files |

### Sheet: Approved_MLOs

| Field | Value |
|-------|-------|
| Sheet ID | `13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY` |
| Tab | `MLOs` |
| Columns | First name, Last name, Main phone, Secondary phone, Additional phone, Email, NMLS ID, NMLS URL (clickable), Company, State, City |

---

## Credentials Summary

| Resource | Value | Env Variable |
|----------|-------|-------------|
| Apify Token (primary) | `$APIFY_TOKEN` (value in `.env`) | `APIFY_TOKEN` |
| Apify Token 2 | `$APIFY_TOKEN_3` (value in `.env`) | `APIFY_TOKEN` |
| Apify Token 3 | `$APIFY_TOKEN_4` (value in `.env`) | `APIFY_TOKEN` |
| Apify Token 4 | `$APIFY_TOKEN` (value in `.env`) | `APIFY_TOKEN` |
| Apify Token 5 | `$APIFY_TOKEN_5` (value in `.env`) | `APIFY_TOKEN` |
| Playwright Actor ID | `MpRbnNmVAoj5RC1Ma` | — |
| 2Captcha Key | `$TWOCAPTCHA_KEY` (value in `.env`) | `TWOCAPTCHA_KEY` |
| Google OAuth token | `/home/julio/projects/NMLS_lead_gen/oauth_token.json` | — |
| Google OAuth client | `/home/julio/projects/MLOs_scrape/oauth_client.json` | — |

---

## Quick Execution Guide for Agents

### ★ Rate.com Local HTTP Scraper (Primary)

```bash
cd /home/julio/projects/MLOs_scrape/rate_scrapper

# Full automated pipeline — scrape → enrich → sheet import → archive
python3 pipeline.py <STATE_CODE>

# State codes: il, nv, ca, tx, ny, fl, etc.
# Resume if interrupted:
python3 pipeline.py <STATE_CODE> --resume
# Re-scrape if already done:
python3 pipeline.py <STATE_CODE> --force
# Sheet import only (if already scraped):
python3 pipeline.py <STATE_CODE> --sheet-only
# List state status:
python3 pipeline.py --list
```

### Run NMLS Pipeline (full 7 steps for a company)

```bash
cd /home/julio/projects/MLOs_scrape

# Set credentials
export APIFY_TOKEN="$APIFY_TOKEN"
export TWOCAPTCHA_KEY="$TWOCAPTCHA_KEY"

# Step 1: Company info
python3 custom_playwright_scraper/run_company_test.py <NMLS_ID> \
  --func page_function_company_info.js --label company_info

# Step 2: MLO search
python3 custom_playwright_scraper/run_company_test.py <NMLS_ID> \
  --func page_function_company_mlos.js --label company_verify

# Step 3: Batch enrichment in batches of 10
python3 custom_playwright_scraper/run_batch_individual_batched.py \
  custom_playwright_scraper/tmp/company_verify_<NMLS_ID>_*.json \
  --batch-size 10

# Step 4 + 6: Validate + export
python3 custom_playwright_scraper/export_verified.py \
  custom_playwright_scraper/tmp/batch_individual_<NMLS_ID>_*.json

# Step 7: Push to sheet
python3 custom_playwright_scraper/push_to_sheet.py \
  custom_playwright_scraper/Companies/<company_file>.json
```

### NMLS Batch Enrichment Only (if company_verify already exists)

```bash
python3 custom_playwright_scraper/run_batch_individual_batched.py \
  custom_playwright_scraper/tmp/company_verify_<NMLS_ID>_*.json \
  --batch-size 10
```

### NMLS Export + Sheet Push Only (if batch_individual already exists)

```bash
python3 custom_playwright_scraper/export_verified.py \
  custom_playwright_scraper/tmp/batch_individual_<NMLS_ID>_*.json

python3 custom_playwright_scraper/push_to_sheet.py \
  custom_playwright_scraper/Companies/<company_file>.json
```

---

## Output File Naming Convention

| Pattern | Example | Pipeline |
|---------|---------|----------|
| `{state}_loan_officers_clean.json` | `il_loan_officers_clean.json` | Rate.com (local HTTP) |
| `batch_individual_{id}_{timestamp}.json` | `batch_individual_1020884_20260520_202144.json` | NMLS |
| `company_verify_{id}_{timestamp}.json` | `company_verify_1020884_20260520_183012.json` | NMLS |
| `company_info_{id}_{timestamp}.json` | `company_info_1020884_20260520_190040.json` | NMLS |
| `{CompanyName}_{DDMM}.json` | `i3_Lending_Inc_2005.json` | NMLS (Companies/) |

---

## Key Reference Files

| File | What it contains |
|------|-----------------|
| `rate_scrapper/FORK_GUIDE.md` | How to replicate the local HTTP scraper for any site |
| `rate_scrapper/IMPORTS.md` | Import tracker + sheet reference |
| `custom_playwright_scraper/README.md` | NMLS pipeline — 7 operational steps with commands |
| `custom_playwright_scraper/ARCHITECTURE.md` | NMLS deep dive: CAPTCHA, pitfalls, page function internals |

---

## Important Notes

- All NMLS API calls use `customData` (NOT `pageFunctionInput`) for passing data to the Apify actor
- NMLS search returns false positives (people whose records contain the company ID but work elsewhere) — the `export_verified.py` step handles this validation
- The Google OAuth token auto-refreshes via the included refresh token
- If an Apify token hits its $5/month quota, switch to one of the 4 backup tokens
- The sync endpoint times out at 300s — use the async runner (`run_batch_individual.py`) for batch operations
- **Authorized entity extraction** uses two independent sources: (1) exact "Authorized to Represent" heading match with structured `Company:`/`NMLS ID:` parsing, and (2) direct NMLS ID text scan of the raw page — both always run, deduped by NMLS ID
