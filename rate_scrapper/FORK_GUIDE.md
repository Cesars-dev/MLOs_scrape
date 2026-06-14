# Fork Guide — Replicate This Scraper for Any Server-Rendered Site

This scraper works on a simple insight: **not every site needs a headless browser.** If the server sends HTML, you can scrape it with `urllib` — no Playwright, no Puppeteer, no CAPTCHA solving, no residential proxies.

We went from burning $50/mo on Apify tokens to running 365 officers in ~1 hour on a single machine for zero cost.

## How to Tell if a Site is Scrapable Without a Browser

Open the page in your browser, right-click → **View Page Source** (Ctrl+U). If the data you want (names, IDs, phone numbers, emails) appears in the raw HTML, you're golden. If it's not there and only appears after JavaScript runs, you need a browser engine.

**Test:**
```bash
# Fetch with curl — if you see your data in the output, no JS needed
curl -s "https://example.com/page" | grep "target data"
```

## The Architecture in 3 Files

```
your_project/
├── local_scraper.py     # Core: HTTP fetcher with rate limiting + retries
├── scrape_state.py      # Orchestrator: 3-step scrape for a given region
└── pipeline.py          # Full automation: scrape → enrich → import → archive
```

### 1. `local_scraper.py` — The Heart

This is the only file you need to take to any new site. It handles:

- **Rate limiting** — configurable delay between every request (default 10s)
- **Big pauses** — extra 60s pause every 50 requests to avoid triggering rate limits
- **Retries** — 3 attempts with exponential backoff (2s, 4s, 8s) on 429/5xx/timeout
- **User-Agent spoofing** — looks like a real Chrome browser
- **HTML extraction** — returns raw HTML for your parsers to consume

```python
from local_scraper import fetch_url

data = fetch_url("https://example.com/page")
html = data[0]["html"]  # raw HTML to parse
```

### 2. `scrape_state.py` — The Patterns

This is where you write **regex parsers** for your specific site. The 3-step pattern:

| Step | What | Why |
|------|------|-----|
| 1 | Scrape index page → extract sub-page URLs | e.g. state page → city links |
| 2 | Scrape each sub-page → extract list items | e.g. city page → officer list |
| 3 | Scrape each item's detail page → enrich | e.g. profile page → email + phone types |

**Key regex patterns used for rate.com:**

```python
# Extract links from index page (Step 1)
CITY_RE = re.compile(r'href="(/path/[a-z\-]+)"')

# Extract items from listing page (Step 2)
ITEM_RE = re.compile(r'([A-Z][a-zA-Z\s]+).*?ID\s*#\s*(\d+)')

# Extract emails from detail page (Step 3)
EMAIL_RE = re.compile(r'([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-z]+)')

# Extract phone type from HTML class names (Step 3)
PHONE_TYPE_RE = re.compile(r'class="(phone|mobile)[^"]*".*?\((\d{3})\)\s*(\d{3}[-\s]\d{4})')
```

### 3. `pipeline.py` — The Automation

Wraps everything with:
- **SQLite tracking** — remembers which states are done, pending, or failed
- **Checkpoints** — saves progress every 10 profiles so you can resume if interrupted
- **Heartbeat** — reports progress every 5 minutes
- **Auto-import** — pushes results to Google Sheets
- **Auto-archive** — moves raw files to `tmp/archive/` after completion, leaving only clean JSON

## Full Scraper Structure

This is the complete file tree of the working scraper. Everything lives in one folder:

```
rate_scrapper/          ← the whole scraper
├── local_scraper.py                     ← HTTP fetcher (urllib) — rate limiting, retries, big pauses
├── scrape_state.py                      ← Regex parsers + 3-step orchestration
├── pipeline.py                          ← Full automation (SQLite tracking, checkpoints, heartbeat, sheet push)
├── import_ca_batch.py                   ← Google Sheets import function
├── db.py                                ← SQLite state tracking
├── FORK_GUIDE.md                        ← This file
├── IMPORTS.md                           ← Import tracker (superseded by SQLite)
├── get_states.py                        ← US state codes + names lookup
├── retry_phones.py                      ← Retry failed phone extractions
├── fill_missing_mobiles.py              ← Backfill missing mobile numbers
├── monitor_tx.py                        ← Monitor ongoing scrapes
└── tmp/                                 ← Output directory (created on first run)
    ├── {state}_loan_officers_clean.json ← Final clean output
    └── archive/                         ← Archived raw files per run
```

You only need **4 core files** to get started. The rest are utilities.

### The 4 Files You Need

| # | File | Absolute Path (this project) | Purpose |
|---|------|------------------------------|---------|
| 1 | `local_scraper.py` | `/home/julio/projects/MLOs_scrape/rate_scrapper/local_scraper.py` | HTTP fetcher — **copy as-is, change nothing** |
| 2 | `scrape_state.py` | `/home/julio/projects/MLOs_scrape/rate_scrapper/scrape_state.py` | Regex parsers — **replace all extract_* functions** |
| 3 | `pipeline.py` | `/home/julio/projects/MLOs_scrape/rate_scrapper/pipeline.py` | Automation — **minor config changes** |
| 4 | `import_ca_batch.py` | `/home/julio/projects/MLOs_scrape/rate_scrapper/import_ca_batch.py` | Sheet push — **update SHEET_ID + field map** |

### Agent Instructions: How to Copy & Set Up a Fork

Given a new target site, an AI agent should:

1. **Copy the 4 core files** to a new project directory:
   ```bash
   mkdir -p /path/to/new-project
   cp /home/julio/projects/MLOs_scrape/rate_scrapper/local_scraper.py /path/to/new-project/
   cp /home/julio/projects/MLOs_scrape/rate_scrapper/scrape_state.py /path/to/new-project/
   cp /home/julio/projects/MLOs_scrape/rate_scrapper/pipeline.py /path/to/new-project/
   cp /home/julio/projects/MLOs_scrape/rate_scrapper/import_ca_batch.py /path/to/new-project/
   ```

2. **Test if the site is scrapable:**
   ```bash
   curl -s "https://target-site.com/page" | grep "expected-data"
   # If data appears in raw HTML → proceed. If not → need a browser.
   ```

3. **Edit `scrape_state.py`** — replace all `extract_*` functions with new regex parsers for your site's HTML. Keep the `run_actor_scrape()` wrapper and the `main()` orchestration flow unchanged.

4. **Edit `pipeline.py`** — update `STATE_NAMES` dict to your region list, update the `do_sheet_import()` field map.

5. **Edit `import_ca_batch.py`** — change `SHEET_ID` to your Google Sheet ID, adjust the `rows` builder to match your fields.

6. **Run:**
   ```bash
   cd /path/to/new-project
   python3 pipeline.py <region_code>
   ```

### Data Flow — How the Code Connects

Here's exactly how the files call each other. An agent needs this to know what to keep and what to replace:

```
pipeline.py                          ← ENTRY POINT
├── from local_scraper import fetch_url      (via scrape_state.run_actor_scrape)
├── from scrape_state import *               (imports all extract_* functions)
├── from import_ca_batch import import_to_sheet  (sheet push)
├── from db import init_db, upsert_state...     (SQLite tracking)
│
│   pipeline.main():
│   ├── calls run_actor_scrape(url) → calls fetch_url(url) → returns HTML
│   ├── calls extract_cities_from_state_page(html)    ← YOU REPLACE
│   ├── calls extract_officers_from_city_page(html)   ← YOU REPLACE
│   ├── calls extract_profile_data(html, officer)     ← YOU REPLACE
│   ├── saves checkpoint JSON every 10 profiles
│   ├── calls do_sheet_import() → import_to_sheet()
│   └── archives raw files to tmp/archive/
│
scrape_state.py                      ← PARSERS (replace the guts)
├── run_actor_scrape(url) → calls local_scraper.fetch_url(url)
├── extract_cities_from_state_page(data, state_code)    ← REWRITE FOR YOUR SITE
├── extract_officers_from_city_page(data, state_name)   ← REWRITE FOR YOUR SITE
├── extract_profile_data(data, officer)                 ← REWRITE FOR YOUR SITE
├── build_city_phone_lookup(state_code)
└── main() — standalone CLI (pipeline.py imports from here)
│
local_scraper.py                     ← HTTP ENGINE (copy as-is)
└── fetch_url(url, label, max_retries=3)
    ├── _wait_interval() — rate limiting + big pause logic
    ├── urllib.request.urlopen() — the actual HTTP call
    └── returns [{"uid", "url", "html"}] or None
│
import_ca_batch.py                   ← SHEET PUSH (update config)
└── import_to_sheet(officers, sheet_id)
    ├── loads OAuth token from file
    ├── builds Google Sheets service
    └── appends rows to sheet
│
db.py                                ← SQLITE TRACKING (copy as-is)
├── init_db()
├── upsert_state(code, status, ...)
├── get_state(code)
└── get_pending_states()
```

**The rule of thumb:** `local_scraper.py` and `db.py` are pure infrastructure — copy unchanged. `scrape_state.py` is where 80% of your work goes (writing regex parsers). `pipeline.py` and `import_ca_batch.py` need config tweaks only.

## How to Fork for Your Site

### Step 1: Copy the 4 core files

```bash
cp local_scraper.py     your-project/
cp scrape_state.py      your-project/
cp pipeline.py          your-project/
cp import_ca_batch.py   your-project/
```

### Step 2: Replace the regex parsers in `scrape_state.py`

Delete the existing `extract_cities_*`, `extract_officers_*`, `extract_profile_*` functions and write your own. Open your site's HTML, find the patterns, write regexes that capture what you need.

**Pro tips for regex parsing:**
- Use `re.DOTALL` for multi-line matches
- Use `re.findall()` for simple extractions, `re.finditer()` when you need to correlate multiple captures
- Always deduplicate results (use a `seen` set on a unique ID field)
- Test on a single page before scaling up

### Step 3: Configure rate limits

```python
# In local_scraper.py
_MIN_INTERVAL = 5.0        # seconds between requests (start conservative)
_BIG_PAUSE_EVERY = 50      # big pause every N requests
_BIG_PAUSE_SECONDS = 60    # how long the big pause lasts
```

Start with 10s and work down. If you get HTTP 429s, increase. If you get 403s, you may need better headers or cookies.

### Step 4: Set up Google Sheets import

Copy `import_ca_batch.py` and update:
- `SHEET_ID` — your sheet's ID
- `OAUTH_TOKEN` / `OAUTH_CLIENT` — paths to your OAuth credentials
- The `rows` builder — map your fields to columns

### Step 5: Run

```bash
python3 pipeline.py <region_code>
```

## When NOT to Use This Approach

You need a real browser (Playwright/Puppeteer/Selenium) when:
- Data loads via JavaScript/fetch after page load
- The page uses client-side rendering (React/Angular/Vue SPA)
- CAPTCHAs appear on every request
- The site requires login with session management
- Content is behind click-to-expand or infinite scroll that needs interaction

## The Cost Difference

| Approach | Cost | Speed | Reliability |
|----------|------|-------|-------------|
| **Local HTTP** (`urllib`) | **$0** | ~5-6 profiles/min | ✅ No dependencies |
| Apify Playwright actor | $5-50/month | ~10-20 profiles/min | ❌ Key rotation, timeouts |
| Firecrawl API | $20-50/month | ~5-10 pages/min | ❌ API key expiry |
| Residential proxies + browser | $50-500/month | varies | ❌ CAPTCHA solving |

## Files Reference

| File | Purpose | You Need to Change? |
|------|---------|---------------------|
| `local_scraper.py` | HTTP fetcher, rate limiting, retries | Rate limit constants only |
| `scrape_state.py` | Regex parsers + orchestration | **Yes — replace parsers** |
| `pipeline.py` | Automation, checkpoints, sheet import | Minor (sheet ID, field map) |
| `import_ca_batch.py` | Google Sheets push | Sheet ID, field columns |
| `db.py` | SQLite state tracking | No |
| `get_states.py` | Get all state codes (rate.com specific) | Replace with your region list |
| `retry_phones.py` | Retry failed phone extractions | Yes — adapt regex |
| `fill_missing_mobiles.py` | Backfill missing mobile numbers | Yes — adapt regex |
| `monitor_tx.py` | Monitor ongoing scrapes | No |
