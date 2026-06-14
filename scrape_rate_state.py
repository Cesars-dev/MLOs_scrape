#!/usr/bin/env python3
"""
Firecrawl-based scraper for rate.com MLOs by state.

3-Step Pipeline (fully automated):
  1. Get city links from state index page
  2. Extract officers from each city page
  3. Enrich each officer from their profile page (email + phone type)

Usage:
  python3 scrape_rate_state.py <2-LETTER-CODE> [--batch-size N]

Examples:
  python3 scrape_rate_state.py hi           # Hawaii (16 officers)
  python3 scrape_rate_state.py ca           # California (168 officers)
  python3 scrape_rate_state.py az --batch-size 10

Output:
  tmp/<state>_loan_officers_clean.json  — final enriched output
  tmp/<state>_city_extraction.json      — intermediate (Step 2, basic info)

Requires:
  FIRECRAWL_API_KEY env var (or uses default key from project)
"""

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

# ── Configuration ──────────────────────────────────────────────────────────

API_KEY = os.environ["SUGARPIXELS_FIRECRAWL_API_KEY"]

STATE_NAMES = {
    "al": "Alabama",    "ak": "Alaska",      "az": "Arizona",
    "ar": "Arkansas",   "ca": "California",  "co": "Colorado",
    "ct": "Connecticut","de": "Delaware",     "fl": "Florida",
    "ga": "Georgia",    "hi": "Hawaii",       "id": "Idaho",
    "il": "Illinois",   "in": "Indiana",      "ia": "Iowa",
    "ks": "Kansas",     "ky": "Kentucky",     "la": "Louisiana",
    "me": "Maine",      "md": "Maryland",     "ma": "Massachusetts",
    "mi": "Michigan",   "mn": "Minnesota",    "ms": "Mississippi",
    "mo": "Missouri",   "mt": "Montana",      "ne": "Nebraska",
    "nv": "Nevada",     "nh": "New Hampshire","nj": "New Jersey",
    "nm": "New Mexico", "ny": "New York",     "nc": "North Carolina",
    "nd": "North Dakota","oh": "Ohio",         "ok": "Oklahoma",
    "or": "Oregon",     "pa": "Pennsylvania", "ri": "Rhode Island",
    "sc": "South Carolina","sd": "South Dakota","tn": "Tennessee",
    "tx": "Texas",      "ut": "Utah",          "vt": "Vermont",
    "va": "Virginia",   "wa": "Washington",    "wv": "West Virginia",
    "wi": "Wisconsin",  "wy": "Wyoming",       "dc": "District of Columbia",
}

# ── Regex Patterns ─────────────────────────────────────────────────────────

# Step 1: Extract city links from state index markdown
# Pattern: [CityName(count)](url)
CITY_LINK_RE = re.compile(
    r'\[([A-Za-z\s]+)\((\d+)\)\]\((https://www\.rate\.com/loan-officers/[a-z\-]+)'
)

# Step 2: Extract officers from city page markdown
# Pattern: [Name](profile_url) ... NMLS # ... (phone)
OFFICER_RE = re.compile(
    r'\[([A-Z][a-zA-Z\s\'\-]+?)\]\((https://www\.rate\.com/loan-officers/[a-z\-]+-\d+)\)'
    r'.*?NMLS\s*#\s*(\d+).*?\((\d{3})\)\s*(\d{3}[-\s]\d{4})',
    re.DOTALL
)

# Step 3: Extract email from profile markdown
EMAIL_RE = re.compile(
    r'\[([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.(?:com|net|org|io))\]'
)

# Step 3: Extract phone type from profile HTML
PHONE_TYPE_RE = re.compile(
    r'font-icons-(phone|mobile)[^>]*>.*?\((\d{3})\)\s*(\d{3}[-\s]\d{4})'
)

# ── Helpers ────────────────────────────────────────────────────────────────

def scrape_url(url: str, formats: list = None) -> dict:
    """Call Firecrawl /v1/scrape and return the JSON response."""
    if formats is None:
        formats = ["markdown"]
    payload = json.dumps({"url": url, "formats": formats})
    resp = subprocess.run(
        ["curl", "-s", "-X", "POST", "https://api.firecrawl.dev/v1/scrape",
         "-H", f"Authorization: Bearer {API_KEY}",
         "-H", "Content-Type: application/json",
         "-d", payload],
        capture_output=True, text=True, timeout=60
    )
    result = json.loads(resp.stdout)
    if not result.get("success"):
        print(f"  ⚠ Firecrawl error for {url}: {result.get('error', 'unknown')}")
        return None
    return result["data"]


def fix_name(name: str) -> str:
    """Fix camelCase spacing in names from city pages."""
    name = re.sub(r'([a-z])([A-Z])', r'\1 \2', name)
    name = re.sub(r'\s*-\s*', ' - ', name)
    name = re.sub(r'\s+', ' ', name).strip()
    return name


def format_phone(area: str, rest: str) -> str:
    """Normalize phone to (XXX) XXX-XXXX format."""
    rest_clean = rest.replace("-", " ").strip()
    parts = rest_clean.split()
    if len(parts) == 2:
        return f"({area}) {parts[0]}-{parts[1]}"
    return f"({area}) {rest_clean}"


def deduplicate_by_nmls(officers: list) -> list:
    """Deduplicate by NMLS ID, keeping first occurrence."""
    seen = set()
    result = []
    for o in officers:
        nid = o["nmls_id"]
        if nid not in seen:
            seen.add(nid)
            result.append(o)
    return result

# ── Pipeline Steps ─────────────────────────────────────────────────────────

def step1_city_links(state_code: str):
    """Step 1: Scrape state index page → extract city URLs."""
    print(f"\n{'='*60}")
    print(f"STEP 1: Get city links for {state_code.upper()}")
    print(f"{'='*60}")

    url = f"https://www.rate.com/loan-officers/{state_code}"
    data = scrape_url(url, ["markdown"])
    if not data:
        print("  ✗ Failed to scrape state index page")
        return []

    md = data.get("markdown", "")
    cities = []
    for m in CITY_LINK_RE.finditer(md):
        cities.append({
            "name": m.group(1).strip(),
            "count": int(m.group(2)),
            "url": m.group(3)
        })

    print(f"  Found {len(cities)} cities/pages with officers")
    for c in cities:
        print(f"    {c['name']:25s} ({c['count']:3d} officers)  {c['url']}")
    return cities


def step2_extract_officers(cities: list, state_code: str, state_name: str, batch_size: int = 5):
    """Step 2: Scrape each city page → extract officers (basic info)."""
    print(f"\n{'='*60}")
    print(f"STEP 2: Extract officers from {len(cities)} city pages")
    print(f"{'='*60}")

    all_officers = []
    city_urls = [c["url"] for c in cities]

    for i in range(0, len(city_urls), batch_size):
        batch = city_urls[i:i + batch_size]
        procs = []
        for cu in batch:
            p = subprocess.Popen(
                ["curl", "-s", "-X", "POST", "https://api.firecrawl.dev/v1/scrape",
                 "-H", f"Authorization: Bearer {API_KEY}",
                 "-H", "Content-Type: application/json",
                 "-d", json.dumps({"url": cu, "formats": ["markdown"]})],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            procs.append((cu, p))

        for cu, p in procs:
            try:
                stdout, _ = p.communicate(timeout=30)
                result = json.loads(stdout)
                if not result.get("success"):
                    print(f"  ⚠ Failed: {cu}")
                    continue
                md = result["data"]["markdown"]

                for m in OFFICER_RE.finditer(md):
                    name = fix_name(m.group(1))
                    profile_url = m.group(2)
                    nmls_id = m.group(3)
                    phone = format_phone(m.group(4), m.group(5))

                    all_officers.append({
                        "name": name,
                        "state": state_name,
                        "nmls_id": nmls_id,
                        "phone_office": phone,
                        "phone_mobile": "",
                        "email": "",
                        "website": "rate.com",
                        "url": profile_url
                    })
                print(f"  ✓ {cu}")
            except Exception as e:
                print(f"  ✗ Error for {cu}: {e}")

        time.sleep(0.5)  # Be gentle with the API

    # Deduplicate by NMLS ID
    unique = deduplicate_by_nmls(all_officers)
    print(f"\n  Total officers found: {len(all_officers)}")
    print(f"  After dedup by NMLS:  {len(unique)}")

    return unique


def step3_enrich(officers: list, batch_size: int = 5):
    """Step 3: Scrape each officer profile → enrich with email + phone type."""
    print(f"\n{'='*60}")
    print(f"STEP 3: Enrich {len(officers)} officers from profile pages")
    print(f"{'='*60}")

    enriched = []
    profile_urls = [o["url"] for o in officers]

    for i in range(0, len(profile_urls), batch_size):
        batch_indices = list(range(i, min(i + batch_size, len(profile_urls))))
        batch_urls = [profile_urls[j] for j in batch_indices]

        procs = []
        for pu in batch_urls:
            p = subprocess.Popen(
                ["curl", "-s", "-X", "POST", "https://api.firecrawl.dev/v1/scrape",
                 "-H", f"Authorization: Bearer {API_KEY}",
                 "-H", "Content-Type: application/json",
                 "-d", json.dumps({"url": pu, "formats": ["markdown", "html"]})],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE
            )
            procs.append((pu, p))

        for idx, (pu, p) in enumerate(procs):
            officer_idx = batch_indices[idx]
            officer = officers[officer_idx]
            try:
                stdout, _ = p.communicate(timeout=30)
                result = json.loads(stdout)
                if not result.get("success"):
                    print(f"  ⚠ Failed: {officer['name']}")
                    enriched.append(officer)
                    continue

                md = result["data"].get("markdown", "")
                html = result["data"].get("html", "")

                # Extract email from markdown
                emails = EMAIL_RE.findall(md)
                if emails:
                    officer["email"] = emails[0]

                # Extract phone type from HTML
                phone_matches = PHONE_TYPE_RE.findall(html)
                office_phones = []
                mobile_phones = []
                for ptype, area, rest in phone_matches:
                    phone = format_phone(area, rest)
                    if ptype == "phone":
                        office_phones.append(phone)
                    else:
                        mobile_phones.append(phone)

                if office_phones:
                    officer["phone_office"] = office_phones[0]
                if mobile_phones:
                    officer["phone_mobile"] = mobile_phones[0]

                enriched.append(officer)
                status = f"email={'✓' if officer['email'] else '✗'} "
                status += f"office={'✓' if officer['phone_office'] else '✗'} "
                status += f"mobile={'✓' if officer['phone_mobile'] else '✗'}"
                print(f"  {idx:3d}. {officer['name']:30s}  {status}")

            except Exception as e:
                print(f"  ✗ Error for {officer['name']}: {e}")
                enriched.append(officer)

        time.sleep(0.5)

    # Re-deduplicate after enrichment
    enriched = deduplicate_by_nmls(enriched)
    return enriched


def save_json(data: list, filepath: str):
    """Save data to JSON file."""
    os.makedirs(os.path.dirname(filepath) or ".", exist_ok=True)
    with open(filepath, "w") as f:
        json.dump(data, f, indent=2)
    print(f"\n  💾 Saved {len(data)} officers to {filepath}")


# ── Main ───────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 scrape_rate_state.py <2-LETTER-CODE> [--batch-size N]")
        print("Example: python3 scrape_rate_state.py hi")
        sys.exit(1)

    state_code = sys.argv[1].lower()
    batch_size = 5
    for i, arg in enumerate(sys.argv):
        if arg == "--batch-size" and i + 1 < len(sys.argv):
            batch_size = int(sys.argv[i + 1])

    if state_code not in STATE_NAMES:
        print(f"Unknown state code: {state_code}")
        print(f"Valid codes: {', '.join(sorted(STATE_NAMES.keys()))}")
        sys.exit(1)

    state_name = STATE_NAMES[state_code]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_path = f"tmp/{state_code}_loan_officers"

    print(f"\n{'#'*60}")
    print(f"# Scraping rate.com — {state_name} ({state_code.upper()})")
    print(f"# Batch size: {batch_size}")
    print(f"{'#'*60}")

    # Step 1: Get city links
    cities = step1_city_links(state_code)
    if not cities:
        print("No cities found. Exiting.")
        sys.exit(1)

    # Step 2: Extract officers from city pages
    officers = step2_extract_officers(cities, state_code, state_name, batch_size)
    if not officers:
        print("No officers found. Exiting.")
        sys.exit(1)

    # Save intermediate result
    intermediate_path = f"tmp/{state_code}_city_extraction.json"
    save_json(officers, intermediate_path)

    # Step 3: Enrich from profile pages
    enriched = step3_enrich(officers, batch_size)

    # Save final result
    final_path = f"tmp/{state_code}_loan_officers_clean.json"
    save_json(enriched, final_path)

    # Summary
    print(f"\n{'='*60}")
    print(f"COMPLETE — {state_name} ({state_code.upper()})")
    print(f"  Officers found:    {len(officers)}")
    print(f"  Enriched profiles: {sum(1 for o in enriched if o['email'])} with email")
    print(f"  With office phone: {sum(1 for o in enriched if o['phone_office'])}")
    print(f"  With mobile phone: {sum(1 for o in enriched if o['phone_mobile'])}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
