# MLO Scraper Project

## Pipelines

| Pipeline | Description | Status | Docs |
|----------|-------------|--------|------|
| **rate.com** (Local HTTP) | Scrape MLOs by state via `urllib` — no JS, no CAPTCHA, no proxies, $0 cost | ✅ **Primary** | [`rate_scrapper/`](rate_scrapper/) |
| **NMLS Consumer Access** (Playwright + 2Captcha) | Scrape company MLOs via BotDetect CAPTCHA solving | ✅ Active | [`custom_playwright_scraper/README.md`](custom_playwright_scraper/README.md) |

---

## ★ Rate.com — Local HTTP Scraper (Primary)

**Location:** [`rate_scrapper/`](rate_scrapper/)

No JS, no CAPTCHA, no proxies, no API keys. rate.com is server-rendered HTML.
Uses `urllib` with polite rate limiting: 10s between requests, 60s big pause every 50, 3 retries on failure.

### Quick Start

```bash
cd rate_scrapper/

# Full pipeline — scrape, enrich, auto-import to sheet, archive
python3 pipeline.py il

# Other options
python3 pipeline.py il --resume        # Resume interrupted
python3 pipeline.py il --force         # Re-scrape
python3 pipeline.py il --sheet-only    # Sheet import only
python3 pipeline.py --list             # Show state status
```

### Completed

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

View: `python3 -c "import sqlite3; conn=sqlite3.connect('rate_scrapper/states.db'); [print(r) for r in conn.execute('SELECT state_code,state_name,total_officers,clean_json FROM scraped_states ORDER BY total_officers DESC')]"`

### Sheet

- **URL:** https://docs.google.com/spreadsheets/d/1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA
- **Tab:** Officers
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

---

## NMLS Consumer Access Pipeline

**Location:** `custom_playwright_scraper/` — full documentation in that folder's `README.md`

Scrapes MLO data from [NMLS Consumer Access](https://www.nmlsconsumeraccess.org/) using the `apify/playwright-scraper` actor with residential proxies and 2Captcha for BotDetect CAPTCHA solving.

### Pipeline Steps

| Step | Script | Output |
|------|--------|--------|
| 1. Get company legal name | `run_company_test.py --func page_function_company_info.js` | `runs/company_info/` |
| 2. List all MLOs for a company | `run_company_test.py --func page_function_company_mlos.js` | `runs/company_mlos/` |
| 3. Enrich all MLOs (batches of 10) | `run_batch_individual_batched.py` | `runs/individual/` (JSON) — two-source authorized entity parser |
| 4. Export verified by sponsor | `export_verified.py` | `runs/individual/` (JSON + CSV) |
| 5. Push to Google Sheet | `push_to_sheet.py` | `Approved_MLOs` sheet → `MLOs` tab |

### Quick Start

```bash
cd /home/julio/projects/MLOs_scrape

# Step 1: Get company legal name
python3 custom_playwright_scraper/run_company_test.py 1020884 \
  --func page_function_company_info.js --label company_info

# Step 2: List all MLOs
python3 custom_playwright_scraper/run_company_test.py 1020884 \
  --func page_function_company_mlos.js --label company_verify

# Step 3: Enrich all MLOs in batches of 10
python3 custom_playwright_scraper/run_batch_individual_batched.py \
  custom_playwright_scraper/tmp/company_verify_1020884_*.json \
  --batch-size 10

# Step 4: Export verified MLOs (sponsor matches target)
python3 custom_playwright_scraper/export_verified.py \
  custom_playwright_scraper/tmp/batch_individual_1020884_*.json

# Step 5: Push to Google Sheet
python3 custom_playwright_scraper/push_to_sheet.py \
  custom_playwright_scraper/Companies/i3_Lending_Inc_2005.json
```

### Key Files

| File | Purpose |
|------|---------|
| `rate_scrapper/README.md` | Rate.com Playwright pipeline docs |
| `rate_scrapper/ARCHITECTURE.md` | Rate.com architecture deep-dive |
| `rate_scrapper/scrape_state.py` | Rate.com state scraper (3-step) |
| `custom_playwright_scraper/README.md` | NMLS pipeline documentation |
| `custom_playwright_scraper/page_function_batch_individual.js` | NMLS batch enrichment page function |
| `custom_playwright_scraper/run_batch_individual.py` | NMLS async batch runner |
| `custom_playwright_scraper/export_verified.py` | NMLS sponsor cross-reference + CSV export |
| `custom_playwright_scraper/push_to_sheet.py` | Push verified MLOs to Approved_MLOs sheet |
| `custom_playwright_scraper/runs/` | Organized successful outputs by type |

### Google Sheets

| Sheet | ID | URL |
|-------|----|-----|
| **Approved_MLOs** (NMLS results) | `13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY` | [Open](https://docs.google.com/spreadsheets/d/13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY) |
| **Rate_Mlos** (rate.com results) | `1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA` | [Open](https://docs.google.com/spreadsheets/d/1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA) |

**Auth:** OAuth token at `/home/julio/projects/NMLS_lead_gen/oauth_token.json` with client config at `/home/julio/projects/MLOs_scrape/oauth_client.json`. Auto-refreshes via refresh token. Reuse `google.oauth2.credentials.Credentials` + `googleapiclient.discovery.build` pattern from `import_ca_batch.py`.

---

## Apify Key Rotation

**Location:** [`apify_key_rotation/`](apify_key_rotation/)

A standalone key rotation engine shared across projects. Keys stored in local PostgreSQL (`control.apify_keys` in Docker Postgres container). Supports round-robin selection, health tracking, auto-disable after 3 consecutive failures, and monthly quota refresh.

### Integrated Pipelines

| Pipeline | Integration | Since |
|----------|------------|-------|
| **Rate.com (Playwright)** — `scrape_state.py` | Auto-loads keys from DB, pre-flights with real actor probe, rotates on quota exhaustion, prints key-usage summary | ✅ Integrated |
| **Rate.com (Playwright)** — `pipeline.py` | Same rotation inherited through `run_actor_scrape()` | ✅ Integrated |
| **Rate.com (Playwright)** — `retry_phones.py` | Same rotation inherited through `run_actor_scrape()` | ✅ Integrated |
| **NMLS Consumer Access** — `custom_playwright_scraper/` | Uses `call_apify_with_rotation()` directly | ✅ Standalone |

| File | Purpose |
|------|---------|
| `apify_key_rotation/apify_key_rotation.py` | Rotation engine — `load_keys()`, `call_apify_with_rotation()`, `check_all_keys()` |
| `apify_key_rotation/apify_key_rotation_guide.md` | Full documentation — DB schema, key inventory, rotation logic, usage examples |

### Quick Usage

```python
import sys
sys.path.insert(0, "apify_key_rotation")
from apify_key_rotation import load_keys, call_apify_with_rotation

results, key = call_apify_with_rotation("MpRbnNmVAoj5RC1Ma", payload)
```

### Health Check

```bash
python3 apify_key_rotation/apify_key_rotation.py check
```

See [`apify_key_rotation/apify_key_rotation_guide.md`](apify_key_rotation/apify_key_rotation_guide.md) for full DB schema, key inventory (10 keys × $5 = $50/mo pool), and integration examples.
