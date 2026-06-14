# Batch B: va, oh, tn, mn, ny (~172 officers)

## Batch A — Complete ✅

| Order | State | Code | Listed | Status |
|-------|-------|------|-------:|--------|
| 1 | Massachusetts | `ma` | 62 | ✅ done (62/62/62) |
| 2 | North Carolina | `nc` | 56 | ✅ done (56/56/56) |
| 3 | Colorado | `co` | 47 | ✅ done (47/47/47) |
| 4 | Pennsylvania | `pa` | 45 | ✅ done (45/45/45) |
| | **Total** | | **210** | **All 210 — 100% enriched + imported** |

## Batch B Targets

| Order | State | Code | Listed | Cumulative |
|-------|-------|------|-------:|-----------:|
| 1 | Virginia | `va` | 41 | 41 |
| 2 | Ohio | `oh` | 37 | 78 |
| 3 | Tennessee | `tn` | 34 | 112 |
| 4 | Minnesota | `mn` | 32 | 144 |
| 5 | New York | `ny` | 28 | 172 |

## Execution Plan

```bash
cd /home/julio/projects/MLOs_scrape/rate_scrapper

# Run sequentially in background:
nohup python3 pipeline.py va &
nohup python3 pipeline.py oh &
nohup python3 pipeline.py tn &
nohup python3 pipeline.py mn &
nohup python3 pipeline.py ny &
```

Each state takes ~2-3 hours. Batch B total: ~10-15 hours at 10s intervals.

## After Each State

1. Update `states.db` with `total_officers` and `clean_json` path.
2. Update `IMPORTS.md` — mark state in Batch B table, add to Scrape Progress, add to Sheet Import Progress.
3. Update `README.md` Completed States table.

## IMPORTS.md — Updates Needed

### 1. Mark Batch A as done, add Batch B section

Replace the Batch A section with one marked complete, add a new Batch B In Progress section.

### 2. Add new states to Scrape Progress table

Insert rows for MA(62), NC(56), CO(47), PA(45) into the main progress table (sorted by officer count DESC). Change header from "11 Tracked States" to "12+ Tracked States". Update subtotal.

### 3. Update Google Sheet Import Progress

Add rows for each new state as they're imported. Update the total row.

### 4. Remove re-scrape notes for CA, AL, HI

These states stay as SQL records only (`total_officers` in `states.db`, data already in Google Sheet from Firecrawl). No re-scrape needed. Update their notes to "SQL record only, sheet data intact".

## Notes

- CA (168), AL (6), HI (16) — **will NOT be re-scraped**. Their data lives in the Google Sheet from the Firecrawl imports. `states.db` keeps `total_officers` counts as records. `clean_json` stays NULL.
- OAuth credentials are configured and working — sheet imports happen automatically.
- Vermont (`vt`) and DC (`dc`) have 0 listed officers — skip.
- Available states beyond Batch B: IN (27), MI (27), OR (27), MD (24), ID (21), RI (19), SC (18), WI (16), others (<15 each).
