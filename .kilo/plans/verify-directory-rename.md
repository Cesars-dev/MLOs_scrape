# Plan: Verify Directory Rename — `custom_RATE_MLOs_scrapper_test` → `rate_scrapper`

## Summary

The directory was renamed from `custom_RATE_MLOs_scrapper_test` to `rate_scrapper`, and a blanket `sed` replaced
`custom_RATE_MLOs_scrapper_test` → `rate_scrapper` in all `.py` and `.md` files. However, the `sed` only matched
the exact string `custom_RATE_MLOs_scrapper_test` — it missed all references to the **older** directory name
`custom_RATE_MLOs_scrapper` (without `_test` suffix) that exist in several files. Two actual code bugs were also
found.

---

## Audit Results

### Issue 1 — CRITICAL BUG: `fill_missing_mobiles.py` line 31 — `BASE_DIR` undefined

**File:** `rate_scrapper/fill_missing_mobiles.py:31`
**Line:** `OAUTH_CLIENT = os.path.join(BASE_DIR, 'oauth_client.json')`
**Bug:** `BASE_DIR` is never defined in this file. Will raise `NameError` at runtime when `connect_sheets()` is called.
**Fix:** Change to `OAUTH_CLIENT = os.path.join(SCRAPER_DIR, 'oauth_client.json')` (matching the pattern used by `import_ca_batch.py`). Remove dead `BASE_DIR` references.

---

### Issue 2 — Medium: `root README.md` lines 122-124 — stale directory name

**File:** `README.md:122-124`
**Lines:**
```
| `custom_RATE_MLOs_scrapper/README.md` | Rate.com Playwright pipeline docs |
| `custom_RATE_MLOs_scrapper/ARCHITECTURE.md` | Rate.com architecture deep-dive |
| `custom_RATE_MLOs_scrapper/scrape_state.py` | Rate.com state scraper (3-step) |
```
**Impact:** Cosmetic only — these are markdown docs links. If someone clicks them in a markdown viewer, they'll
be broken. The files now live at `rate_scrapper/...`.
**Fix:** Replace `custom_RATE_MLOs_scrapper/` → `rate_scrapper/` on these 3 lines.

---

### Issue 3 — Low: `IMPORTS.md` line 30 — stale path in comment

**File:** `IMPORTS.md:30`
**Line:** `Script: custom_RATE_MLOs_scrapper/retry_nj_phones.py`
**Impact:** Cosmetic. The referenced script `retry_nj_phones.py` doesn't exist anymore (it was part of the old
pipeline). Even the historical path is wrong.
**Fix:** Replace `custom_RATE_MLOs_scrapper/retry_nj_phones.py` → `rate_scrapper/retry_phones.py` (the current name).

---

### Issue 4 — Low: `plans/mobile_fill_plan.md` and `plans/mobile_fill_execution.md` — stale paths

**Files:**
- `plans/mobile_fill_plan.md` — 10 references to `custom_RATE_MLOs_scrapper/...`
- `plans/mobile_fill_execution.md` — 9 references to `custom_RATE_MLOs_scrapper/...`

**Impact:** Cosmetic — these are plan documents, not live code. They reference a directory that no longer exists
and files that may have moved.
**Action:** Skip unless actively needed. These are historical execution plans.

---

### ✅ Not broken — no action needed

| File | Reason |
|------|--------|
| `rate_scrapper/setup_db.py:13-14` | Path `_archive/custom_RATE_MLOs_scrapper_20260601_035019/` is a **real directory** that wasn't renamed. Still valid. |
| `rate_scrapper/archive/apify_archive/` | Historical docs. Nothing imports them. |
| `_archive/` | Historical backup. Nothing imports them. |
| `.kilo/plans/*.md` | Historical plans. Nothing executes them. |
| `rate_scrapper/retry_phones.py` | Docstrings updated correctly by sed. No code paths. |
| `rate_scrapper/get_states.py` | Docstrings updated correctly by sed. No code paths. |
| `rate_scrapper/monitor_tx.py` | Uses absolute `BASE_DIR` from line 8, `rate_scrapper/tmp` in line 9 is correct. |
| `rate_scrapper/import_ca_batch.py` | Uses `os.path.dirname(__file__)` → resolves to `rate_scrapper/`. OAUTH paths correct. |
| `rate_scrapper/pipeline.py` | No hardcoded directory name — uses `db.py` and `scrape_state.py` imports. |
| `rate_scrapper/scrape_state.py` | No hardcoded directory name — uses relative paths via `SCRIPT_DIR`. |
| `rate_scrapper/db.py` | Uses `os.path.dirname(__file__)` — resolves to `rate_scrapper/`. Correct. |
| `rate_scrapper/local_scraper.py` | No directory-dependent code. |
| `rate_scrapper/states.db` | Moved with the directory. |
| `rate_scrapper/pipeline.db` | Moved with the directory. |

---

## Execution Checklist

1. Fix `fill_missing_mobiles.py:31` — `BASE_DIR` → `SCRAPER_DIR`
2. Fix `README.md:122-124` — `custom_RATE_MLOs_scrapper/` → `rate_scrapper/`
3. Fix `IMPORTS.md:30` — `custom_RATE_MLOs_scrapper/retry_nj_phones.py` → `rate_scrapper/retry_phones.py`
4. Optionally fix `plans/mobile_fill_plan.md` and `plans/mobile_fill_execution.md` (cosmetic, skip if these plans are dead)

### Verification

After fixing, run:
```bash
grep -rn "custom_RATE_MLOs_scrapper" --include="*.py" --include="*.md" /home/julio/projects/MLOs_scrape/ | grep -v "/_archive/" | grep -v "/archive/" | grep -v "/\.kilo/plans/" | grep -v "__pycache__"
```

This should return zero live-code hits (only archive/plan hits remain, which are safe).
