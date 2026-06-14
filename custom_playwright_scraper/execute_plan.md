# Execution Plan — Fallback for Failed Enrichments

## Context

- 72 MLOs imported to sheet
- 21 failed to enrich (no `sponsor` / `represented` / company match extracted)
- Root cause: the page function searches for 3 different strings to find the employer section, but some NMLS pages use different wording or split the heading across lines

---

## Step 1 — Fix heading search to cover all variants

**Files:**
- `page_function_batch_individual.js`
- `page_function_individual.js`

**Current search strings (all 3 exist):**
1. `"authorized to represent"`
2. `"authorized company"`
3. `"sponsor"` (in `page_function_company_mlos.js`)

**Fix:** Normalize the heading search — split into two passes:
- Pass 1: scan for any line containing `"authorized"` — if found, check next 3 lines for `"represent"` (catches `"Authorized Company(ies)\nto Represent"` across lines)
- Pass 2: if no authorized heading found, fall back to `"sponsor"` or `"employer"` or `"company"` text matches

Also add a fallback: if `authorized_entities` array is still empty after heading parsing, scan all remaining text for NMLS ID patterns that might indicate company entries.

---

## Step 2 — Verify fix on small batch first (batch of 10)

Before running all 21, test on the first 10 to confirm the fix works.

### Filter 10 from the 21 unmatched

```bash
cd /home/julio/projects/MLOs_scrape
export APIFY_TOKEN="$APIFY_TOKEN"
export TWOCAPTCHA_KEY="$TWOCAPTCHA_KEY"

# Create input with just 10 unmatched MLOs
python3 -c "
import json
with open('custom_playwright_scraper/tmp/company_verify_2123511_remaining_43.json') as f:
    data = json.load(f)
# Take first 10
batch = data[:10]
with open('custom_playwright_scraper/tmp/batch_10_test.json', 'w') as f:
    json.dump(batch, f)
print(f'Testing on {len(batch)} MLOs')
"
```

### Run enrichment on batch of 10

```bash
python3 custom_playwright_scraper/run_batch_individual.py \
  custom_playwright_scraper/tmp/batch_10_test.json \
  --max-batch 10
```

---

## Step 3 — Evaluate success rate before continuing

After the first batch completes:

```bash
# Check how many got authorized_entities
python3 -c "
import json, glob
files = glob.glob('custom_playwright_scraper/tmp/batch_individual_2123511_*.json')
latest = sorted(files)[-1]
with open(latest) as f:
    data = json.load(f)
total = len(data)
with_auth = sum(1 for r in data if r.get('authorized_entities'))
print(f'Total: {total}, With authorized_entities: {with_auth}, Success rate: {with_auth/total*100:.0f}%')
"
```

**Decision rules:**
- If success rate ≥ 80% (8 of 10 have `authorized_entities`): proceed with remaining 11
- If success rate < 80%: investigate what the 2+ failures have in common (different page layout? different heading text?) and fix again, re-run the same 10
- **Do not re-run forever** — max 3 attempts on the first batch. After 3 attempts, manually inspect the stubborn failures.

---

## Step 4 — Process remaining in batches

After the fix is validated on the first 10:

```bash
# Process remaining 11
python3 custom_playwright_scraper/run_batch_individual.py \
  custom_playwright_scraper/tmp/batch_10_test.json \
  --max-batch 10 \
  --resume
```

Or run the full remaining 21 (if first 10 were run in isolation):

```bash
python3 custom_playwright_scraper/run_batch_individual.py \
  custom_playwright_scraper/tmp/company_verify_2123511_remaining_43.json
```

---

## Step 5 — Export verified and push

```bash
# Export with fallback
python3 custom_playwright_scraper/export_verified.py \
  custom_playwright_scraper/tmp/batch_individual_2123511_<timestamp>.json \
  --target "Glory Mortgage LLC"

# Push to sheet
python3 custom_playwright_scraper/push_to_sheet.py \
  custom_playwright_scraper/Companies/<company_file>.json
```

---

## Summary of changes needed

| File | Change |
|------|--------|
| `page_function_batch_individual.js` | Multi-pass heading search: authorized (split-line) → sponsor/employer fallback → full text scan for NMLS ID patterns |
| `page_function_individual.js` | Same fix |
| `export_verified.py` | Already has `authorized_entities` fallback — verify it works with new data |

## Rule

**Max 3 attempts on the first batch of 10. If not working after 3, stop and inspect the page HTML manually.**
