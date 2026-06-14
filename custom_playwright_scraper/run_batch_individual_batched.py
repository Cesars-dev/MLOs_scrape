#!/usr/bin/env python3
"""Batch-scrape MLOs in small batches and merge into one output.

Usage:
    python3 run_batch_individual_batched.py <company_verify_json> [--batch-size 10] [--token TOKEN]
"""

import json, os, sys, time, urllib.request, urllib.error

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
API_TOKEN = os.environ['APIFY_TOKEN']
TWOCAPTCHA_KEY = os.environ['TWOCAPTCHA_KEY']
ACTOR_ID = 'MpRbnNmVAoj5RC1Ma'

def api_get(path):
    url = f"https://api.apify.com/v2/{path}?token={API_TOKEN}"
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode('utf-8'))

def api_post(path, payload):
    url = f"https://api.apify.com/v2/{path}?token={API_TOKEN}"
    body = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode('utf-8'))

def load_page_function():
    path = os.path.join(SCRIPT_DIR, 'page_function_batch_individual.js')
    with open(path) as f:
        return f.read()

def run_batch(mlos, company_id, batch_num, total_batches):
    js_code = load_page_function()
    custom_data = {
        "mode": "batch_individual",
        "mlos": [{"nmls_id": m["nmls_id"], "name": m["name"], "url": m.get("url", "")} for m in mlos],
        "company_id": company_id,
        "twocaptchaApiKey": TWOCAPTCHA_KEY,
    }
    run_input = {
        "startUrls": [{"url": "https://www.nmlsconsumeraccess.org/"}],
        "pageFunction": js_code,
        "customData": custom_data,
        "proxyConfiguration": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]},
        "pageFunctionTimeoutSecs": 600,
        "pageLoadTimeoutSecs": 120,
        "browserType": "chromium",
        "headless": True,
        "waitUntil": "domcontentloaded",
    }

    total = len(mlos)
    print(f"\n--- Batch {batch_num}/{total_batches} ({total} MLOs) ---")
    t0 = time.time()

    start_resp = api_post(f"acts/{ACTOR_ID}/runs", run_input)
    run_id = start_resp.get('data', {}).get('id')
    if not run_id:
        print(f"  ERROR: No run ID: {json.dumps(start_resp, indent=2)[:300]}")
        return []

    print(f"  Run ID: {run_id}")
    print(f"  Started: {time.strftime('%H:%M:%S')}")

    status = ''
    while status not in ('SUCCEEDED', 'FAILED', 'TIMED-OUT', 'ABORTED'):
        time.sleep(30)
        try:
            status_resp = api_get(f"actor-runs/{run_id}")
            status = status_resp.get('data', {}).get('status', 'UNKNOWN')
            elapsed = time.time() - t0
            print(f"  [{elapsed:5.0f}s] status={status}")
        except Exception as e:
            print(f"  Poll error: {e}")

    elapsed = time.time() - t0
    print(f"  Finished: {status} after {elapsed:.0f}s")

    if status != 'SUCCEEDED':
        try:
            detail = api_get(f"actor-runs/{run_id}")
            err_msg = detail.get('data', {}).get('errorMessage', 'No details')
            print(f"  Error: {err_msg[:500]}")
        except Exception as e:
            print(f"  Detail fetch error: {e}")
        return []

    try:
        items_url = f"https://api.apify.com/v2/actor-runs/{run_id}/dataset/items?token={API_TOKEN}&format=json"
        req = urllib.request.Request(items_url)
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode('utf-8')
            data = json.loads(raw)
    except Exception as e:
        print(f"  Dataset fetch error: {e}")
        return []

    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and 'results' in item:
                return item.get('results', [])
        return data
    if isinstance(data, dict):
        return data.get('results', [])
    return []

def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <company_verify_json> [--batch-size N] [--token TOKEN]")
        sys.exit(1)

    src_path = sys.argv[1]
    batch_size = 10
    if '--batch-size' in sys.argv:
        idx = sys.argv.index('--batch-size')
        if idx + 1 < len(sys.argv):
            batch_size = int(sys.argv[idx + 1])
    if '--token' in sys.argv:
        idx = sys.argv.index('--token')
        if idx + 1 < len(sys.argv):
            global API_TOKEN
            API_TOKEN = sys.argv[idx + 1]

    with open(src_path) as f:
        src = json.load(f)
    if isinstance(src, list):
        wrapper = src[0] if src else src
    else:
        wrapper = src
    mlos = wrapper.get('mlos', [])
    if not mlos:
        print(f"No MLOs found in {src_path}")
        sys.exit(1)

    company_id = wrapper.get('company_id', 'unknown')
    total = len(mlos)
    print(f"\n{'='*60}")
    print(f"Batched individual scrape: {total} MLOs in batches of {batch_size}")
    print(f"Company ID: {company_id}")
    print(f"{'='*60}")

    chunks = [mlos[i:i+batch_size] for i in range(0, total, batch_size)]
    all_results = []
    total_errors = 0

    for idx, chunk in enumerate(chunks, 1):
        results = run_batch(chunk, company_id, idx, len(chunks))
        all_results.extend(results)
        errors_in_batch = [r for r in results if r.get('error')] if results else []
        successes = [r for r in results if not r.get('error')] if results else []
        total_errors += len(errors_in_batch)
        print(f"  Batch {idx}: {len(successes)} success, {len(errors_in_batch)} errors")
        for e in errors_in_batch:
            print(f"    ERROR: {e.get('nmls_id','?')} | {e.get('name','?')} | {e.get('error','')}")
        # Partial save after each batch
        partial = {
            "source": "batch_individual",
            "company_id": company_id,
            "total_mlos": total,
            "batches_completed": idx,
            "batches_total": len(chunks),
            "successes": len(all_results) - total_errors,
            "errors": total_errors,
            "results": all_results,
        }
        partial_path = os.path.join(SCRIPT_DIR, 'tmp', f'batch_individual_{company_id}_partial.json')
        with open(partial_path, 'w') as f:
            json.dump([partial], f, indent=2, default=str)
        print(f"  Partial saved: {partial_path}")

    ts = time.strftime('%Y%m%d_%H%M%S')
    out_path = os.path.join(SCRIPT_DIR, 'tmp', f'batch_individual_{company_id}_{ts}.json')
    combined = {
        "source": "batch_individual",
        "company_id": company_id,
        "total_mlos": total,
        "successes": total - total_errors,
        "errors": total_errors,
        "results": all_results,
    }
    with open(out_path, 'w') as f:
        json.dump([combined], f, indent=2, default=str)
    print(f"\n{'='*60}")
    print(f"✅ Saved: {out_path}")
    print(f"   {len(all_results)} total results ({total - total_errors} success, {total_errors} errors)")

    # Also save latest pointer
    latest_path = os.path.join(SCRIPT_DIR, 'tmp', f'batch_individual_{company_id}_LATEST.json')
    with open(latest_path, 'w') as f:
        json.dump(combined, f, indent=2, default=str)
    print(f"   Latest pointer: {latest_path}")

    return out_path

if __name__ == '__main__':
    main()
