# Rate.com Scraper — Import Tracker

> **Note:** This file tracks all scraped states and batch progress.
> Run `python3 pipeline.py --list` for pipeline-specific status.
> Run `python3 -c "import sqlite3; conn=sqlite3.connect('states.db'); [print(r) for r in conn.execute('SELECT state_code,state_name,total_officers,clean_json FROM scraped_states ORDER BY total_officers DESC')]"` for full DB state.

**Sheet:** [Rate_Mlos](https://docs.google.com/spreadsheets/d/1e5QcCvFEmlb7-tLkzZlilC_2438-nOEyK5vcf7n2pwA/edit)
**Sheet tab:** Officers

---

## Scrape Progress — 15 Tracked States

| State | Code | Officers | Email | Office | Mobile | JSON | Notes |
|-------|------|----------|-------|--------|--------|------|-------|
| Illinois | `il` | 365 | 365 | 365 | 365 | `tmp/il_loan_officers_clean.json` | Fully enriched |
| New Jersey | `nj` | 123 | 123 | 122 | 110 | `tmp/nj_loan_officers_clean.json` | Fully enriched |
| Florida | `fl` | 112 | 112 | 112 | 112 | `tmp/fl_loan_officers_clean.json` | Fully enriched |
| Texas | `tx` | 96 | 96 | 92 | 80 | `tmp/tx_loan_officers_clean.json` | Fully enriched |
| **Massachusetts** | `ma` | **62** | **62** | **62** | **62** | `tmp/ma_loan_officers_clean.json` | Batch A |
| **North Carolina** | `nc` | **56** | **56** | **56** | **56** | `tmp/nc_loan_officers_clean.json` | Batch A |
| **Colorado** | `co` | **47** | **47** | **47** | **47** | `tmp/co_loan_officers_clean.json` | Batch A |
| **Pennsylvania** | `pa` | **45** | **45** | **45** | **45** | `tmp/pa_loan_officers_clean.json` | Batch A |
| Washington | `wa` | 40 | 40 | 40 | 40 | `tmp/wa_loan_officers_clean.json` | Fully enriched |
| Arizona | `az` | 32 | 32 | 32 | 32 | `tmp/az_loan_officers_clean.json` | Fully enriched |
| Nevada | `nv` | 25 | 25 | 25 | 25 | `tmp/nv_loan_officers_clean.json` | Fully enriched |
| Hawaii | `hi` | 16 | — | — | — | ❌ lost | Needs re-scrape |
| California | `ca` | 168 | — | — | — | ❌ lost | Needs re-scrape |
| Alabama | `al` | 6 | — | — | — | ❌ lost | Needs re-scrape |
| Alaska | `ak` | 3 | 3 | 3 | 3 | `tmp/ak_loan_officers_clean.json` | Fully enriched |
| **Subtotal** | | **1196** | **1006** | **1001** | **977** | | **12 of 15 present** |

---

## Batch A — Complete ✅

| Order | State | Code | Listed | Status |
|-------|-------|------|-------:|--------|
| 1 | Massachusetts | `ma` | 62 | ✅ done (62/62/62) |
| 2 | North Carolina | `nc` | 56 | ✅ done (56/56/56) |
| 3 | Colorado | `co` | 47 | ✅ done (47/47/47) |
| 4 | Pennsylvania | `pa` | 45 | ✅ done (45/45/45) |
| | **Total** | | **210** | **210 of 210 — Batch A complete** |

Each state: pipeline.py handles scrape → enrich → sheet import → archive automatically.
Expected ~2-3 hours per state at 10s intervals.

---

## Import Sessions

### 2026-05-26

| State | Objects | Indices | Rows | Last Entry |
|-------|---------|---------|------|------------|
| Alaska | 1–3 | `[0:3]` | 3 | Sasha Hopper (NMLS 199727) |
| Arizona | 1–20 | `[0:20]` | 20 | Matthew Carr (NMLS 1047441) |
| Arizona | 21–31 | `[20:31]` | 11 | Alysha Sorensen (NMLS 2398189) |
| Hawaii | (pre-imported) | — | 16 | (marked complete) |
| **Total** | | | **50** | |

### 2026-05-26 (Late)

| State | Objects | Indices | Rows | Last Entry |
|-------|---------|---------|------|------------|
| Florida | 1–112 | `[0:112]` | 112 | Julia Colon (NMLS 369806) |
| **Total** | | | **112** | |

### 2026-05-28

| State | Objects | Indices | Rows | Last Entry |
|-------|---------|---------|------|------------|
| New Jersey | 1–123 | `[0:123]` | 123 | Seth Tilli (NMLS 35402) |
| **Total** | | | **123** | |

---

## Google Sheet Import Progress

| State | Imported | Total | Status |
|-------|----------|-------|--------|
| Illinois | 365 | 365 | ✅ Complete |
| New Jersey | 123 | 123 | ✅ Complete |
| Florida | 112 | 112 | ✅ Complete |
| Texas | 96 | 96 | ✅ Complete |
| Washington | 40 | 40 | ✅ Complete |
| Arizona | 32 | 32 | ✅ Complete |
| Nevada | 25 | 25 | ✅ Complete |
| Hawaii | 16 | 16 | ✅ Complete (Firecrawl) |
| California | 168 | 168 | ✅ Complete (Firecrawl) |
| Alabama | 6 | 6 | ✅ Complete (Firecrawl) |
| Alaska | 3 | 3 | ✅ Complete |
| **Subtotal (legacy)** | **986** | **986** | ✅ **All legacy states imported** |
| Massachusetts | 62 | 62 | ✅ Complete |
| North Carolina | 56 | 56 | ✅ Complete |
| Colorado | 47 | 47 | ✅ Complete |
| Pennsylvania | 45 | 45 | ✅ Complete |
| **Total** | **1196** | **1196** | ✅ **All 12 completed states imported** |
