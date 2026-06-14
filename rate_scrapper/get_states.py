#!/usr/bin/env python3
"""Scrape all US state links from rate.com/loan-officers.

No Apify/Playwright needed — the page is plain server-rendered HTML.

Output:
  rate_scrapper/tmp/rate_states.json  — list of {code, name, url} for each state

Usage:
  python3 get_states.py
"""

import json, os, re, urllib.request

URL = "https://www.rate.com/loan-officers"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tmp')

STATE_NAMES = {
    "ak": "Alaska", "al": "Alabama", "ar": "Arkansas", "az": "Arizona",
    "ca": "California", "co": "Colorado", "ct": "Connecticut",
    "de": "Delaware", "fl": "Florida", "ga": "Georgia", "hi": "Hawaii",
    "ia": "Iowa", "id": "Idaho", "il": "Illinois", "in": "Indiana",
    "ks": "Kansas", "ky": "Kentucky", "la": "Louisiana", "ma": "Massachusetts",
    "md": "Maryland", "me": "Maine", "mi": "Michigan", "mn": "Minnesota",
    "mo": "Missouri", "ms": "Mississippi", "mt": "Montana", "nc": "North Carolina",
    "nd": "North Dakota", "ne": "Nebraska", "nh": "New Hampshire",
    "nj": "New Jersey", "nm": "New Mexico", "nv": "Nevada", "ny": "New York",
    "oh": "Ohio", "ok": "Oklahoma", "or": "Oregon", "pa": "Pennsylvania",
    "ri": "Rhode Island", "sc": "South Carolina", "sd": "South Dakota",
    "tn": "Tennessee", "tx": "Texas", "ut": "Utah", "va": "Virginia",
    "vt": "Vermont", "wa": "Washington", "wi": "Wisconsin", "wv": "West Virginia",
    "wy": "Wyoming", "dc": "District of Columbia",
}

def main():
    print(f"Fetching {URL}...")
    req = urllib.request.Request(URL, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as resp:
        html = resp.read().decode('utf-8')

    codes = sorted(set(re.findall(r'/loan-officers/([a-z]{2})[\"\\\']', html)))

    states = []
    for code in codes:
        name = STATE_NAMES.get(code, code.upper())
        states.append({
            "code": code,
            "name": name,
            "url": f"https://www.rate.com/loan-officers/{code}",
        })

    # Check for missing states
    scraped_codes = {s["code"] for s in states}
    all_codes = set(STATE_NAMES.keys())
    missing = all_codes - scraped_codes
    if missing:
        print(f"  ⚠ Missing from page: {', '.join(sorted(missing))}")
        for code in sorted(missing):
            states.append({
                "code": code,
                "name": STATE_NAMES[code],
                "url": f"https://www.rate.com/loan-officers/{code}",
            })

    os.makedirs(OUT_DIR, exist_ok=True)
    out_path = os.path.join(OUT_DIR, "rate_states.json")
    with open(out_path, 'w') as f:
        json.dump(states, f, indent=2)

    print(f"\n✅ Saved {len(states)} states to {out_path}")
    for s in states:
        print(f"   {s['code']:4s} {s['name']:20s} {s['url']}")

    # Also print which we already have data for
    existing = set()
    for fname in os.listdir(OUT_DIR):
        m = re.match(r'([a-z]{2})_loan_officers_clean\.json', fname)
        if m:
            existing.add(m.group(1))
    print(f"\nAlready scraped: {', '.join(sorted(existing))}")
    print(f"Still needed:    {', '.join(sorted(set(s['code'] for s in states) - existing))}")

if __name__ == '__main__':
    main()
