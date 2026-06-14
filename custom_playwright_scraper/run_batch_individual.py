#!/usr/bin/env python3
"""Batch-scrape all MLOs from a company_verify JSON in a SINGLE Apify actor run.

Uses async run (not sync) to bypass the 300s limit on the sync endpoint.
Polls for completion, then downloads results.

Usage:
    python3 run_batch_individual.py <company_verify_json> [--token TOKEN]
    python3 run_batch_individual.py tmp/company_verify_1020884_20260520_183012.json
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

def run_single_batch(mlos, company_id):
    """Run a single actor batch and return (data, run_id, out_path)."""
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
        "pageFunctionTimeoutSecs": 1800,
        "pageLoadTimeoutSecs": 120,
        "browserType": "chromium",
        "headless": True,
        "waitUntil": "domcontentloaded",
    }

    total = len(mlos)
    print(f"\nStarting async actor run for {total} MLOs...")
    t0 = time.time()

    start_resp = api_post(f"acts/{ACTOR_ID}/runs", run_input)
    run_id = start_resp.get('data', {}).get('id')
    if not run_id:
        print(f"ERROR: No run ID in response: {json.dumps(start_resp, indent=2)[:500]}")
        return {"error": "no_run_id"}, None, None

    print(f"  Run ID: {run_id}")
    print(f"  Started at: {time.strftime('%H:%M:%S')}")
    print(f"  Estimated: ~{total * 20 // 60}-{total * 30 // 60} min for {total} MLOs")
    print(f"  Polling every 30s...")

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
    print(f"\nRun finished: {status} after {elapsed:.0f}s ({elapsed/60:.1f} min)")

    data = None
    if status == 'SUCCEEDED':
        try:
            items_url = f"https://api.apify.com/v2/actor-runs/{run_id}/dataset/items?token={API_TOKEN}&format=json"
            req = urllib.request.Request(items_url)
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode('utf-8')
                data = json.loads(raw)
            print(f"  Dataset items: {len(data) if isinstance(data, list) else 'object'}, {len(raw)} bytes")
        except Exception as e:
            print(f"  Error fetching dataset: {e}")
    else:
        try:
            detail = api_get(f"actor-runs/{run_id}")
            err_msg = detail.get('data', {}).get('errorMessage', 'No details')
            print(f"  Error: {err_msg[:500]}")
            data = {"error": f"Run {status}", "errorMessage": err_msg}
        except Exception as e:
            data = {"error": f"Run {status}", "detail_fetch_error": str(e)}

    ts = time.strftime('%Y%m%d_%H%M%S')
    out_path = os.path.join(SCRIPT_DIR, 'tmp', f'batch_individual_{company_id}_{ts}.json')
    with open(out_path, 'w') as f:
        json.dump(data, f, indent=2, default=str)
    print(f"\nSaved: {out_path}")

    return data, run_id, out_path

def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <company_verify_json> [--token TOKEN]")
        sys.exit(1)

    src_path = sys.argv[1]

    if '--token' in sys.argv:
        idx = sys.argv.index('--token')
        if idx + 1 < len(sys.argv):
            global API_TOKEN
            API_TOKEN = sys.argv[idx + 1]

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
    company_id = wrapper.get('company_id', 'unknown')

    print(f"\n{'='*60}")
    print(f"Batch individual scrape: {total} MLOs")
    print(f"Company ID: {company_id}")
    print(f"Token: {API_TOKEN[:15]}...{API_TOKEN[-5:]}")
    print(f"{'='*60}")

    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        if attempt > 1:
            print(f"\n{'='*60}")
            print(f"Retry {attempt}/{max_attempts} — previous run had 0 successes")
            print(f"{'='*60}")

        data, run_id, out_path = run_single_batch(mlos, company_id)
        if data is None:
            print("ERROR: Failed to start actor run")
            sys.exit(1)

        if isinstance(data, list):
            combined = {"results": data}
            for item in data:
                if isinstance(item, dict) and 'results' in item:
                    combined = item
                    break
            data = combined

        results = data.get('results', []) if isinstance(data, dict) else []
        successes = [r for r in results if not r.get('error')]
        errors_list = [r for r in results if r.get('error')]

        print(f"Results: {len(successes)} success, {len(errors_list)} errors of {total}")

        for r in successes[:15]:
            phones = r.get('phones', [])
            print(f"  {r.get('nmls_id','?'):7s} | {r.get('name','?'):30s} | {phones[0] if phones else '':15s} | sponsor={r.get('current_sponsor','')}")
        if len(successes) > 15:
            print(f"  ... and {len(successes)-15} more successes")

        for r in errors_list:
            print(f"  ERROR: {r.get('nmls_id','?')} | {r.get('name','?')} | {r.get('error','')}")

        if successes:
            print(f"\n✅ {len(successes)}/{total} MLOs scraped successfully on attempt {attempt}")
            return out_path
        elif attempt < max_attempts:
            print(f"\n⚠️  0 successes — retrying with fresh actor run (new proxy session)...")
        else:
            print(f"\n❌ All {max_attempts} attempts failed")

    return out_path

if __name__ == '__main__':
    main()
