# apify actor — nmls-consumer-access [ws_tony/nmls-consumer-access] [a7pM2nZ1dcO9vART1]
# Scrapes NMLS Consumer Access for MLO, lender, and branch records
# Bypasses Cloudflare + BotDetect CAPTCHA via CapSolver
# Pricing: $0.05/run + $0.001/record

import json, os, subprocess, sys

ACTOR_ID = "a7pM2nZ1dcO9vART1"
APIFY_TOKEN = os.getenv("APIFY_TOKEN", "")
CAPSOLVER_KEY = os.getenv("CAPSOLVER_API_KEY", "")

TMPDIR = os.path.join(os.path.dirname(__file__), "tmp")

def run_sync(nmls_ids, entity_type="", max_items=100):
    payload = {
        "mode": "by_nmls_id",
        "nmlsIds": nmls_ids,
        "entityType": entity_type,
        "includeDisclosures": True,
        "maxItems": max_items,
        "capsolverApiKey": CAPSOLVER_KEY,
        "proxyConfiguration": {"useApifyProxy": True}
    }

    url = f"https://api.apify.com/v2/acts/{ACTOR_ID}/run-sync-get-dataset-items?token={APIFY_TOKEN}"

    r = subprocess.run(
        ["curl", "-s", "-X", "POST", url,
         "-H", "Content-Type: application/json",
         "-d", json.dumps(payload)],
        capture_output=True, text=True, timeout=120
    )

    result = json.loads(r.stdout)

    if not APIFY_TOKEN:
        print("ERROR: No APIFY_TOKEN set. Export it as env var or add to .env")
        print("Get token at: https://console.apify.com/settings/integrations")
        sys.exit(1)

    return result


if __name__ == "__main__":
    os.makedirs(TMPDIR, exist_ok=True)

    target_id = sys.argv[1] if len(sys.argv) > 1 else "1020884"
    entity_type = sys.argv[2] if len(sys.argv) > 2 else ""

    print(f"Querying NMLS ID: {target_id} (entityType: '{entity_type or 'auto'}')")
    data = run_sync([target_id], entity_type=entity_type)

    outpath = os.path.join(TMPDIR, f"nmls_{target_id}_payload.json")
    with open(outpath, "w") as f:
        json.dump(data, f, indent=2)

    print(f"\nPayload saved to: {outpath}")
    print(json.dumps(data, indent=2)[:2000])