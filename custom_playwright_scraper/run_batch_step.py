#!/usr/bin/env python3
"""Run batch enrichment in groups of 10, one at a time, appending results.

Usage:
    python3 run_batch_step.py <company_verify_json> [--resume]

Saves progress to <company_verify_json>.progress.json and appends to
<company_verify_json>.cumulative.json. If --resume, picks up where left off.
"""

import json, os, sys, time, urllib.request, urllib.error

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
API_TOKEN = os.environ['APIFY_TOKEN']
TWOCAPTCHA_KEY = os.environ['TWOCAPTCHA_KEY']
ACTOR_ID = 'MpRbnNmVAoj5RC1Ma'
BATCH_SIZE = 10
MAX_RETRIES = 3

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
        return None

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
        return None

    try:
        items_url = f"https://api.apify.com/v2/actor-runs/{run_id}/dataset/items?token={API_TOKEN}&format=json"
        req = urllib.request.Request(items_url)
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode('utf-8')
            data = json.loads(raw)
    except Exception as e:
        print(f"  Dataset fetch error: {e}")
        return None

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
        print(f"Usage: {sys.argv[0]} <company_verify_json> [--resume]")
        sys.exit(1)

    src_path = sys.argv[1]
    resume = '--resume' in sys.argv

    with open(src_path) as f:
        src = json.load(f)
    if isinstance(src, list):
        wrapper = src[0] if src else src
    else:
        wrapper = src
    all_mlos = wrapper.get('mlos', [])
    if not all_mlos:
        print(f"No MLOs found in {src_path}")
        sys.exit(1)

    company_id = wrapper.get('company_id', 'unknown')
    total = len(all_mlos)

    # State tracking
    progress_path = src_path + '.progress.json'
    cumulative_path = src_path + '.cumulative.json'

    completed_indices = []
    cumulative_results = []

    if resume and os.path.exists(progress_path):
        with open(progress_path) as f:
            state = json.load(f)
        completed_indices = state.get('completed_indices', [])
        if os.path.exists(cumulative_path):
            with open(cumulative_path) as f:
                cum = json.load(f)
            cumulative_results = cum.get('results', [])
        print(f"Resuming: {len(completed_indices)} batches completed, {len(cumulative_results)} results so far")

    total_batches = (total + BATCH_SIZE - 1) // BATCH_SIZE
    chunks = [all_mlos[i:i+BATCH_SIZE] for i in range(0, total, BATCH_SIZE)]

    for idx, chunk in enumerate(chunks):
        batch_num = idx + 1
        if batch_num in completed_indices:
            print(f"\nBatch {batch_num}/{total_batches} already completed, skipping")
            continue

        batch_results = None
        for attempt in range(1, MAX_RETRIES + 1):
            print(f"\n{'='*60}")
            print(f"Batch {batch_num}/{total_batches}: MLOs {idx*BATCH_SIZE+1}-{min((idx+1)*BATCH_SIZE, total)} of {total}")
            if attempt > 1:
                print(f"  Attempt {attempt}/{MAX_RETRIES}")

            batch_results = run_batch(chunk, company_id, batch_num, total_batches)
            if batch_results is not None:
                errors = [r for r in batch_results if r.get('error')]
                successes = [r for r in batch_results if not r.get('error')]
                print(f"  Batch {batch_num}: {len(successes)} success, {len(errors)} errors")
                for e in errors:
                    print(f"    ERROR: {e.get('nmls_id','?')} | {e.get('name','?')} | {e.get('error','')}")

                if successes:
                    break
                else:
                    print(f"  All failed, retrying...")
                    batch_results = None
            else:
                print(f"  Run failed (actor error), retrying...")

        if batch_results is None:
            print(f"  ❌ Batch {batch_num} failed after {MAX_RETRIES} attempts, skipping")
            continue

        # Success - add to cumulative
        cumulative_results.extend(batch_results)
        completed_indices.append(batch_num)

        # Save progress
        with open(progress_path, 'w') as f:
            json.dump({'completed_indices': completed_indices, 'company_id': company_id}, f)
        with open(cumulative_path, 'w') as f:
            json.dump({
                'source': 'batch_individual',
                'company_id': company_id,
                'batches_completed': len(completed_indices),
                'batches_total': total_batches,
                'total_mlos': total,
                'results': cumulative_results,
            }, f, indent=2, default=str)

        # Show summary
        successes_cum = [r for r in cumulative_results if not r.get('error')]
        errors_cum = [r for r in cumulative_results if r.get('error')]
        print(f"\n✅ Cumulative: {len(successes_cum)} success, {len(errors_cum)} errors of {total} total")

    # Final save with timestamp
    ts = time.strftime('%Y%m%d_%H%M%S')
    final_path = os.path.join(SCRIPT_DIR, 'tmp', f'batch_individual_{company_id}_{ts}.json')
    with open(final_path, 'w') as f:
        json.dump([{
            'source': 'batch_individual',
            'company_id': company_id,
            'total_mlos': total,
            'successes': len([r for r in cumulative_results if not r.get('error')]),
            'errors': len([r for r in cumulative_results if r.get('error')]),
            'results': cumulative_results,
        }], f, indent=2, default=str)
    print(f"\n{'='*60}")
    print(f"Final saved: {final_path}")
    return final_path

if __name__ == '__main__':
    main()
