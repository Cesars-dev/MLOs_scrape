# NMLS Playwright Pipeline — Import Tracker

## Glory Mortgage LLC (NMLS 2123511)

### Pipeline Status

| Stage | Count | Status |
|-------|-------|--------|
| Total MLOs from company search | 93 | done |
| Enriched (batches 1-7) | 70 | done |
| Not yet enriched (batches 8-10) | 23 | pending |
| Verified (matched to Glory) | 58 | done |
| Unmatched (need re-run) | 12 | pending — page function fix needed |
| Pushed to sheet (limit 50) | 50 | done |
| Pending push: verified but not pushed | 8 | ready to push |

### Sheet

- **Sheet ID**: `13Pe6IFImUzbXVgQVpdJET9YaTtx3OphgvI_Y8F-i2LY`
- **Tab**: Glory Mortgage LLC (GID 507767839)
- **Columns**: A-T (20 cols) — A-K: standard MLO fields, L-T: 3 extra sponsor slots
- **Last pushed**: Nathan Lester (NMLS 2560616) — alphabetical limit hit

### Next Steps (in order)

#### Step 1 — Push the 8 verified MLOs already ready

These are verified (sponsor matches Glory Mortgage) but weren't pushed because `--limit 50` truncated at the 50th:

| NMLS ID | Name |
|---------|------|
| 2469314 | Melissa L Tinney |
| 2572724 | Michael David Spector |
| 2257808 | Michael Jay Burkowski |
| 1007875 | Michael Shawn Seely |
| 2067519 | Michael Wheeler |
| 754875 | Michel Saint Convin |
| 1991042 | Miguel Angel Ramos |
| 2560616 | Nathan Lester |

**Command**: `python3 custom_playwright_scraper/push_to_sheet.py custom_playwright_scraper/runs/individual/batch_individual_2123511_20260521_080000_verified.json --limit 58`

⚠ This will **clear and rewrite** the existing sheet tab. If you want to append instead, modify `push_to_sheet.py` to skip row creation if tab exists.

#### Step 2 — Fix page function + re-run the 12 unmatched

The "Authorized to Represent" section parsing is broken — `export_verified.py` search string `'authorized to represent'` doesn't match the actual page heading `'Authorized Company(ies) to Represent'`.

**Action**: Fix search string in `page_function_batch_individual.js` and `page_function_individual.js` to: `lc.indexOf('authorized') >= 0 && lc.indexOf('represent') >= 0`

Then re-run enrichment for these 12 MLOs with the fixed page function.

Expected outcome after re-run + re-verify:
- **4 will likely match** (Glory is in their Authorized section):
  - Catherine Sue Muzaffer (418855) — currently shows "Glory Mortgage Inc"
  - Cheree A Clemons (2630691) — currently shows "Glory Mortgage ,LLC"
  - La Toya Hollice Coleman (1217025) — currently shows "Glory Mortgage LLC"
  - Moses Uchenna Ohale Jr (2310702) — currently shows "Glory Mortgage"
- **8 will stay unmatched** (left company or different company entirely):
  - Chris Leonord, Damien Ali Johnson, Jorge Leonardo Albert Arias — different companies
  - Austin Aronn Young, Balazs Doyle, Brandon Jamal James, Derrick Finch Jr, Joseph N Odell Sr — left Glory

#### Step 3 — Enrich remaining 23 MLOs (batches 8-10)

Not yet enriched:

| # | Name |
|---|------|
| 1 | jimmy attilus |
| 2 | kellen alfred miller |
| 3 | Nicholas Roshon Moore |
| 4 | Nicolas Jose Lorenzo |
| 5 | Oluwatoyin Ajayi |
| 6 | Reina Harris Roman |
| 7 | Ryan Douglas Rickey |
| 8 | Ryan Lee Shanks |
| 9 | Scott Smith |
| 10 | Serge Phanord |
| 11 | Shakieta Smith |
| 12 | Shanida Lamberto |
| 13 | Simon Rhea Jr |
| 14 | TOMMY HERMAN LUJAN |
| 15 | Timothy John Russell |
| 16 | Tomisha Lashae King |
| 17 | Trevor Sweet |
| 18 | UCHENNA KESSINGTON ONYEMOBI |
| 19 | Vanessa Prado Inacio Wilken |
| 20 | Varvensley Octave |
| 21 | Victor Igbozirike Onyeoziri |
| 22 | Victoria Tantsioura |
| 23 | YAHWEH YAHWEH |

**Command**: `python3 custom_playwright_scraper/run_batch_step.py custom_playwright_scraper/tmp/company_verify_2123511_20260521_063007.json --resume`

Then re-run `export_verified.py` on the merged cumulative file, and push to sheet.

### Key Files

| File | Purpose |
|------|---------|
| `tmp/company_verify_2123511_20260521_063007.json` | All 93 MLOs from search |
| `tmp/batch_individual_2123511_20260521_080000.json` | 70 enriched (batches 1-7) |
| `tmp/company_verify_2123511_20260521_063007.json.cumulative.json` | Cumulative enrichment progress |
| `runs/individual/batch_individual_2123511_20260521_080000_verified.json` | 58 verified / 12 unmatched |
| `runs/individual/batch_individual_2123511_20260521_080000_unmatched.json` | 12 unmatched with analysis |
| `memory.md` | Quick status summary |

### Re-run Commands (batch enrichment for the 12 unmatched)

```bash
cd /home/julio/projects/MLOs_scrape
export APIFY_TOKEN="$APIFY_TOKEN"
export TWOCAPTCHA_KEY="$TWOCAPTCHA_KEY"

# After fixing page function:
python3 custom_playwright_scraper/run_batch_individual.py \
  custom_playwright_scraper/tmp/company_verify_2123511_20260521_063007.json

# Then verify + export:
python3 custom_playwright_scraper/export_verified.py \
  custom_playwright_scraper/tmp/batch_individual_2123511_<new_timestamp>.json

# Then push:
python3 custom_playwright_scraper/push_to_sheet.py \
  custom_playwright_scraper/runs/individual/batch_individual_2123511_<new_timestamp>_verified.json
```
