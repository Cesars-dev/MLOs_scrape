#!/usr/bin/env python3
"""Run a page function on Apify playwright-scraper actor.

Usage:
    python3 run_company_test.py <NMLS_ID> [--func <js_file>] [--caption <label>]

Examples:
    python3 run_company_test.py 1020884 --func page_function_company_mlos.js
    python3 run_company_test.py 2108081 --func page_function_individual.js
"""

import json, os, sys, time, urllib.request, urllib.error

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
API_TOKEN = os.environ['APIFY_TOKEN']
TWOCAPTCHA_KEY = os.environ['TWOCAPTCHA_KEY']

def load_page_function(path):
    with open(path) as f:
        return f.read()

def run_actor(js_path, nmls_id, timeout=600000):
    page_function = load_page_function(js_path)

    url = f"https://api.apify.com/v2/acts/MpRbnNmVAoj5RC1Ma/run-sync-get-dataset-items?token={API_TOKEN}&timeout={timeout}"
    payload = {
        "startUrls": [{"url": "https://www.nmlsconsumeraccess.org/"}],
        "pageFunction": page_function,
        "customData": {
            "mode": "company_mlos",
            "nmlsIds": [nmls_id],
            "twocaptchaApiKey": TWOCAPTCHA_KEY,
        },
        "proxyConfiguration": {"useApifyProxy": True, "apifyProxyGroups": ["RESIDENTIAL"]},
        "pageFunctionTimeoutSecs": 600,
        "pageLoadTimeoutSecs": 120,
        "browserType": "chromium", "headless": True, "waitUntil": "domcontentloaded"
    }

    body = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
    print(f"  NMLS ID: {nmls_id}")
    print(f"  JS file: {os.path.basename(js_path)}")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout//1000 + 30) as resp:
            raw = resp.read().decode('utf-8')
            elapsed = time.time() - t0
            print(f"  Response in {elapsed:.1f}s, {len(raw)} bytes")
            return json.loads(raw)
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', errors='replace')[:500]
        elapsed = time.time() - t0
        print(f"  HTTP {e.code} after {elapsed:.1f}s: {body}")
        return {"error": f"HTTP {e.code}"}

def save_results(nmls_id, data, label):
    ts = time.strftime('%Y%m%d_%H%M%S')
    tmp_dir = os.path.join(SCRIPT_DIR, 'tmp')
    os.makedirs(tmp_dir, exist_ok=True)
    path = os.path.join(tmp_dir, f'{label}_{nmls_id}_{ts}.json')
    with open(path, 'w') as f:
        json.dump(data, f, indent=2, default=str)
    print(f"  Saved: {path}")
    return path

def print_summary(data):
    if isinstance(data, dict):
        if "error" in data:
            print(f"  ERROR: {data['error']}")
            return
        mlos = data.get('mlos', [])
        print(f"  MLOs: {len(mlos)}")
        for m in mlos[:5]:
            name = m.get('name', '?')
            nid = m.get('nmls_id', '?')
            phones = m.get('phones', [])
            sponsor = m.get('current_sponsor', '')
            extra = f" | phone={phones[0] if phones else ''} | sponsor={sponsor}" if phones or sponsor else ''
            print(f"    {nid} | {name}{extra}")
        if len(mlos) > 5:
            print(f"    ... and {len(mlos)-5} more")
    elif isinstance(data, list):
        print(f"  List with {len(data)} items")

def main():
    nmls_id = sys.argv[1] if len(sys.argv) > 1 else "1020884"
    func_name = "page_function_company_mlos.js"
    label = "test"

    if '--func' in sys.argv:
        idx = sys.argv.index('--func')
        if idx + 1 < len(sys.argv):
            func_name = sys.argv[idx + 1]
    if '--label' in sys.argv:
        idx = sys.argv.index('--label')
        if idx + 1 < len(sys.argv):
            label = sys.argv[idx + 1]

    js_path = os.path.join(SCRIPT_DIR, func_name)
    if not os.path.exists(js_path):
        print(f"ERROR: {js_path} not found")
        sys.exit(1)

    print(f"\n{'='*50}")
    print(f"Testing: {func_name}")
    print(f"{'='*50}")

    data = run_actor(js_path, nmls_id)
    save_results(nmls_id, data, label)
    print_summary(data)

if __name__ == '__main__':
    main()
