#!/usr/bin/env python3
"""Scrape a rate.com state end-to-end using local HTTP requests.

Replaces the Apify/Playwright actor with direct HTTP fetches since
rate.com is server-rendered HTML (no CAPTCHA, no JS rendering needed).

Usage:
    python3 scrape_state.py <STATE_CODE> [--batch-size N] [--dry-run] [--skip-enrich]

Steps:
  1. Scrape state index page → extract city URLs
  2. Scrape each city page → extract officers (name, NMLS, phone, profile URL)
  3. Scrape each officer profile → extract email + phone type

Output:
  tmp/<code>_loan_officers_clean.json

Examples:
  python3 scrape_state.py ak          # Alaska
  python3 scrape_state.py ak --dry-run  # Just show what would be scraped
"""

import json, os, re, sys, time
from glob import glob

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TMP_DIR = os.path.join(SCRIPT_DIR, 'tmp')

from local_scraper import fetch_url

# ── Regex patterns ──────────────────────────────────────────────────────

# Step 1: City links from state page
CITY_RE = re.compile(
    r'href="(/loan-officers/[a-z]{2}/[a-z\-]+)"[^>]*>([^<]+)'
)

# Step 2: Officer from city page
OFFICER_RE = re.compile(
    r'([A-Z][a-zA-Z\s\'\-]+?)\s*.*?NMLS\s*#\s*(\d+)',
    re.DOTALL
)

# Step 3: Email from profile page
EMAIL_RE = re.compile(
    r'([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.(?:com|net|org|io))'
)

# Profile URL pattern
PROFILE_URL_RE = re.compile(
    r'https://www\.rate\.com/loan-officers/[a-z\-]+-(\d+)'
)


def run_actor_scrape(url, label="scrape"):
    """Fetch a URL via direct HTTP. Replaces the old Apify actor call.

    Returns data in Apify-compatible format: [{"uid", "url", "html"}]
    or None on failure.
    """
    return fetch_url(url, label)


def extract_cities_from_state_page(data, state_code="ak"):
    """Extract city links from state page data."""
    if not data:
        return []

    html = ""
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                html = item.get('html') or item.get('text') or ''
                break
    elif isinstance(data, dict):
        html = data.get('html') or data.get('text') or ''

    if not html:
        print("  No HTML content returned")
        return []

    cities = []
    for m in re.finditer(r'/loan-officers/[a-z]{2}/([a-z\-]+)', html):
        city_slug = m.group(1)
        city_name = city_slug.replace('-', ' ').title()
        city_url = f"https://www.rate.com/loan-officers/{state_code}/{city_slug}"
        if city_url not in [c['url'] for c in cities]:
            cities.append({"name": city_name, "slug": city_slug, "url": city_url})

    return cities


def extract_officers_from_city_page(data, state_name="Alaska"):
    """Extract officers from city page data."""
    if not data:
        return []

    html = ""
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                html = item.get('html') or item.get('text') or ''
                break
    elif isinstance(data, dict):
        html = data.get('html') or data.get('text') or ''

    if not html:
        return []

    officers = []
    profile_matches = list(re.finditer(r'/loan-officers/([a-z\-]+)-(\d+)', html))
    seen_nmls = set()

    all_json_emails = list(set(re.findall(r'"emails":\["([^"]+@[^"]+)"\]', html)))
    BLACKLIST = {"do-not-reply@rate.com", "defaultconsumer2@rate.com",
                 "direct.quote@rate.com", "press@rate.com"}
    officer_emails = [e for e in all_json_emails if e.lower() not in BLACKLIST]

    for m in profile_matches:
        name_slug = m.group(1)
        nmls_id = m.group(2)
        profile_url = f"https://www.rate.com/loan-officers/{name_slug}-{nmls_id}"

        if nmls_id in seen_nmls:
            continue
        seen_nmls.add(nmls_id)

        name = ' '.join(word.capitalize() for word in name_slug.split('-'))

        email = ""
        slug_parts = name_slug.lower().split('-')
        for oe in officer_emails:
            local = oe.split('@')[0].lower()
            if any(part in local for part in slug_parts):
                email = oe
                break

        officers.append({
            "name": name,
            "state": state_name,
            "nmls_id": nmls_id,
            "phone_office": "",
            "phone_mobile": "",
            "email": email,
            "website": "rate.com",
            "url": profile_url,
        })

    return officers


def extract_profile_data(data, officer):
    """Enrich officer from profile page data."""
    if not data:
        return officer

    html = ""
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                html = item.get('html') or item.get('text') or ''
                break
    elif isinstance(data, dict):
        html = data.get('html') or data.get('text') or ''

    if not html:
        return officer

    BLACKLIST = {
        "do-not-reply@rate.com", "defaultconsumer2@rate.com",
        "direct.quote@rate.com", "press@rate.com",
    }

    json_email_match = re.search(r'"emails":\["([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]+)"\]', html)
    if json_email_match:
        email = json_email_match.group(1)
        if email.lower() not in BLACKLIST:
            officer["email"] = email

    if not officer["email"] or officer["email"].lower() in BLACKLIST:
        all_emails = EMAIL_RE.findall(html)
        for e in all_emails:
            if e.lower() not in BLACKLIST:
                officer["email"] = e
                break

    phone_type_re = re.compile(r'font-icons-(phone|mobile)[^>]*>.*?\((\d{3})\)\s*(\d{3}[-\s]\d{4})')
    phone_matches = phone_type_re.findall(html)

    for ptype, area, rest in phone_matches:
        phone = f"({area}) {rest}"
        phone = re.sub(r'\s+', ' ', phone).strip()
        if ptype == "phone":
            if not officer["phone_office"]:
                officer["phone_office"] = phone
        elif ptype == "mobile":
            if not officer["phone_mobile"]:
                officer["phone_mobile"] = phone

    if not officer["phone_mobile"] or not officer["phone_office"]:
        tel_matches = re.findall(r'tel:(\+?\d+)', html)
        for tel in tel_matches:
            if len(tel) >= 10:
                formatted = f"({tel[-10:-7]}) {tel[-7:-4]}-{tel[-4:]}"
                if not officer["phone_office"]:
                    officer["phone_office"] = formatted
                elif not officer["phone_mobile"] and formatted != officer["phone_office"]:
                    officer["phone_mobile"] = formatted

    if not officer["phone_mobile"]:
        broad_phone_re = re.compile(r'\((\d{3})\)\s*(\d{3}[-.\s]\d{4})')
        broad_matches = broad_phone_re.findall(html)
        for area, rest in broad_matches:
            phone = f"({area}) {rest}"
            phone = re.sub(r'\s+', ' ', phone).strip()
            if phone != officer.get("phone_office", "") and not officer["phone_mobile"]:
                officer["phone_mobile"] = phone

    return officer


def build_city_phone_lookup(state_code):
    """Build {nmls_id: branch_phone} from saved city raw HTML files."""
    lookup = {}
    for path in sorted(glob(os.path.join(TMP_DIR, f'{state_code}_*_raw.json'))):
        if 'state_raw' in os.path.basename(path):
            continue
        try:
            with open(path) as f:
                data = json.load(f)
        except (json.JSONDecodeError, IOError):
            continue
        entries = data if isinstance(data, list) else [data]
        for entry in entries:
            html = entry.get('html', '')
            if not html:
                continue
            blocks = re.split(r'<li\s+data-testid="lo-\d+"', html)
            for block in blocks:
                if not block.strip():
                    continue
                nmls_ids = re.findall(r'/loan-officers/[a-z\-]+-(\d+)', block)
                phones = re.findall(
                    r'<a[^>]*class="lo-info phone"[^>]*>\s*(\(?\d{3}\)?\s*\d{3}[-.\s]?\d{4})\s*</a>',
                    block
                )
                if nmls_ids and phones:
                    for n in nmls_ids:
                        if n not in lookup:
                            lookup[n] = phones[0]
    return lookup


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 scrape_state.py <STATE_CODE> [--dry-run] [--skip-enrich]")
        sys.exit(1)

    state_code = sys.argv[1].lower()
    dry_run = '--dry-run' in sys.argv
    skip_enrich = '--skip-enrich' in sys.argv

    state_names = {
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
    state_name = state_names.get(state_code, state_code.upper())

    print(f"\n{'=' * 60}")
    print(f"Scraping rate.com — {state_name} ({state_code.upper()})")
    print(f"{'=' * 60}")

    # ── Step 1: Scrape state index page ──────────────────────────────────
    state_url = f"https://www.rate.com/loan-officers/{state_code}"
    print(f"\nStep 1: State index -> {state_url}")

    if dry_run:
        print("  [DRY RUN] Would scrape state page, extract city URLs")
        cities = [{"name": "Anchorage", "slug": "anchorage",
                    "url": "https://www.rate.com/loan-officers/ak/anchorage"}]
    else:
        data = run_actor_scrape(state_url, f"{state_code}_index")
        cities = extract_cities_from_state_page(data, state_code)
        os.makedirs(TMP_DIR, exist_ok=True)
        if data:
            with open(os.path.join(TMP_DIR, f"{state_code}_state_raw.json"), 'w') as f:
                json.dump(data, f, indent=2, default=str)

    print(f"  Cities found: {len(cities)}")
    for c in cities:
        print(f"    {c['name']:20s} {c['url']}")

    if not cities:
        print("No cities found. Exiting.")
        sys.exit(1)

    # ── Step 2: Scrape each city page ────────────────────────────────────
    all_officers = []
    print(f"\nStep 2: Scrape {len(cities)} city pages")

    for city in cities:
        print(f"\n  City: {city['name']}")

        if dry_run:
            officers = [
                {"name": "Sasha Hopper", "nmls_id": "199727",
                 "url": "https://www.rate.com/loan-officers/sasha-hopper-199727"},
                {"name": "Rich Price", "nmls_id": "2055013",
                 "url": "https://www.rate.com/loan-officers/rich-price-2055013"},
                {"name": "Ian Fryer", "nmls_id": "196963",
                 "url": "https://www.rate.com/loan-officers/ian-fryer-196963"},
            ]
        else:
            data = run_actor_scrape(city['url'], f"{state_code}_{city['slug']}")
            officers = extract_officers_from_city_page(data, state_name)
            if data:
                with open(os.path.join(TMP_DIR, f"{state_code}_{city['slug']}_raw.json"), 'w') as f:
                    json.dump(data, f, indent=2, default=str)

        for o in officers:
            o['state'] = state_name
            o['phone_office'] = o.get('phone_office', "") or ""
            o['phone_mobile'] = o.get('phone_mobile', "") or ""
            o['email'] = o.get('email', "") or ""
            o['website'] = "rate.com"
            all_officers.append(o)
            print(f"    {o['nmls_id']:8s} {o['name']}")

    seen = set()
    unique_officers = []
    for o in all_officers:
        if o['nmls_id'] not in seen:
            seen.add(o['nmls_id'])
            unique_officers.append(o)
    all_officers = unique_officers

    print(f"\n  Total unique officers: {len(all_officers)}")

    if not all_officers:
        print("No officers found. Exiting.")
        sys.exit(1)

    inter_path = os.path.join(TMP_DIR, f"{state_code}_city_extraction.json")
    with open(inter_path, 'w') as f:
        json.dump(all_officers, f, indent=2)
    print(f"  Intermediate: {inter_path}")

    # ── Step 3: Scrape each officer profile ──────────────────────────────
    if skip_enrich:
        print(f"\nStep 3: SKIPPED (--skip-enrich). {len(all_officers)} officers saved without profile enrichment.")
        enriched = all_officers
        final_path = os.path.join(TMP_DIR, f"{state_code}_city_extraction.json")
    else:
        print(f"\nStep 3: Enrich {len(all_officers)} officers from profiles")

        city_phone_lookup = build_city_phone_lookup(state_code)
        if city_phone_lookup:
            print(f"  City phone fallback ready: {len(city_phone_lookup)} officers mapped")

        enriched = []
        for i, officer in enumerate(all_officers):
            print(f"\n  [{i + 1}/{len(all_officers)}] {officer['name']} (NMLS {officer['nmls_id']})")

            if dry_run:
                officer['email'] = f"{officer['name'].split()[0].lower()}@rate.com"
                officer['phone_office'] = "(907) 555-0100"
                officer['phone_mobile'] = "(907) 555-0101"
            else:
                data = run_actor_scrape(officer['url'], f"{state_code}_{officer['nmls_id']}")
                officer = extract_profile_data(data, officer)

                if not officer.get('phone_office') and officer['nmls_id'] in city_phone_lookup:
                    officer['phone_office'] = city_phone_lookup[officer['nmls_id']]

            enriched.append(officer)
            status = f"email={'✓' if officer['email'] else '✗'} "
            status += f"office={'✓' if officer['phone_office'] else '✗'} "
            status += f"mobile={'✓' if officer['phone_mobile'] else '✗'}"
            print(f"    {status}")

        final_path = os.path.join(TMP_DIR, f"{state_code}_loan_officers_clean.json")

    with open(final_path, 'w') as f:
        json.dump(enriched, f, indent=2)
    print(f"\n{'=' * 60}")
    print(f"Saved {len(enriched)} officers to {final_path}")
    print(f"   With email:  {sum(1 for o in enriched if o['email'])}")
    print(f"   With office: {sum(1 for o in enriched if o['phone_office'])}")
    print(f"   With mobile: {sum(1 for o in enriched if o['phone_mobile'])}")
    print(f"{'=' * 60}")


if __name__ == '__main__':
    main()
