#!/usr/bin/env python3
"""Batch scrape all MLOs from a company search result via individual page function.

Usage:
    python3 batch_individual.py <company_verify_json>
    python3 batch_individual.py tmp/company_verify_1020884_20260520_183012.json
"""

import json, os, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
API_TOKEN = os.environ['APIFY_TOKEN']
TWOCAPTCHA_KEY = os.environ['TWOCAPTCHA_KEY']
ACTOR_ID = 'MpRbnNmVAoj5RC1Ma'
MAX_WORKERS = 3

def load_page_function():
    path = os.path.join(SCRIPT_DIR, 'page_function_individual.js')
    with open(path) as f:
        return f.read()

def run_individual(nmls_id, js_code):
    url = f"https://api.apify.com/v2/acts/{ACTOR_ID}/run-sync-get-dataset-items?token={API_TOKEN}&timeout=300000"
    payload = {
        "startUrls": [{"url": "https://www.nmlsconsumeraccess.org/"}],
        "pageFunction": js_code,
        "customData": {
            "mode": "individual",
            "nmlsIds": [nmls_id],
            "twocaptchaApiKey": TWOCAPTCHA_KEY,
        },
        "proxyConfiguration": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]},
        "pageFunctionTimeoutSecs": 300,
        "pageLoadTimeoutSecs": 120,
        "browserType": "chromium", "headless": True, "waitUntil": "domcontentloaded"
    }
    body = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=330) as resp:
            raw = resp.read().decode('utf-8')
            data = json.loads(raw)
            if isinstance(data, list) and len(data) > 0:
                return data[0]
            return {"nmls_id": nmls_id, "error": "empty response"}
    except Exception as e:
        return {"nmls_id": nmls_id, "error": str(e)}

def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <company_verify_json>")
        sys.exit(1)

    src_path = sys.argv[1]
    with open(src_path) as f:
        src = json.load(f)

    if isinstance(src, list):
        wrapper = src[0] if len(src) > 0 else src
    else:
        wrapper = src

    mlos = wrapper.get('mlos', [])
    if not mlos:
        print(f"No MLOs found in {src_path}")
        sys.exit(1)

    total = len(mlos)
    print(f"\nBatch scraping {total} MLOs ({MAX_WORKERS} parallel)...")
    print(f"{'='*50}")

    js_code = load_page_function()
    results = []
    errors = 0
    t0 = time.time()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        fut_map = {}
        for m in mlos:
            nid = m['nmls_id']
            name = m['name']
            fut = pool.submit(run_individual, nid, js_code)
            fut_map[fut] = (nid, name)

        done = 0
        for fut in as_completed(fut_map):
            nid, name = fut_map[fut]
            done += 1
            r = fut.result()
            results.append(r)
            sponsor = r.get('current_sponsor', '')
            phones = r.get('phones', [])
            phone_str = phones[0] if phones else ''
            err = r.get('error', '')
            if err:
                errors += 1
                print(f"  [{done}/{total}] {nid} | {name} | ERROR: {err}")
            else:
                print(f"  [{done}/{total}] {nid} | {name} | {phone_str} | sponsor={sponsor}")

    elapsed = time.time() - t0
    m_per_s = total / elapsed * 60 if elapsed > 0 else 0
    print(f"\n{'='*50}")
    print(f"Done: {total} processed, {errors} errors in {elapsed:.0f}s ({m_per_s:.1f}/min)")

    out = {
        "source": os.path.basename(src_path),
        "company_id": wrapper.get('company_id', ''),
        "total_mlos": total,
        "success": total - errors,
        "errors": errors,
        "elapsed_seconds": round(elapsed),
        "results": results
    }

    ts = time.strftime('%Y%m%d_%H%M%S')
    out_path = os.path.join(SCRIPT_DIR, 'tmp', f'batch_individual_{wrapper.get("company_id", "unknown")}_{ts}.json')
    with open(out_path, 'w') as f:
        json.dump(out, f, indent=2, default=str)
    print(f"Saved: {out_path}")

if __name__ == '__main__':
    main()
