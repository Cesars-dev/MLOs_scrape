#!/usr/bin/env python3
"""Export verified MLOs whose current_sponsor matches a target company.

Usage:
    python3 export_verified.py <batch_individual_json> [--target "Company Name"]
    python3 export_verified.py tmp/batch_individual_1020884_20260520_202144.json
    python3 export_verified.py tmp/batch_individual_1020884_20260520_202144.json --target "i3 Lending Inc."
"""

import json, os, sys, re, csv

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

def normalize(s):
    s = re.sub(r'\b1st\b', 'first', s, flags=re.IGNORECASE)
    s = s.replace('&', 'and')
    return re.sub(r'[\s,.\-]', '', s).lower()

def is_match(sponsor, target):
    if not sponsor:
        return False
    n_sponsor = normalize(sponsor)
    n_target = normalize(target)
    return n_target in n_sponsor or n_sponsor in n_target

def load_results(path):
    with open(path) as f:
        raw = json.load(f)
    if isinstance(raw, list) and len(raw) > 0 and isinstance(raw[0], dict) and 'results' in raw[0]:
        return raw[0]['results']
    if isinstance(raw, dict) and 'results' in raw:
        return raw['results']
    return raw

def clean_phones(phones):
    """Filter out spurious number matches (NMLS ID fragments, 800 numbers)."""
    if not phones:
        return []
    seen = set()
    clean = []
    for p in phones:
        digits = re.sub(r'\D', '', p)
        if digits in seen:
            continue
        seen.add(digits)
        if digits.startswith('031') and len(digits) == 10:
            continue
        if digits.startswith('600') or digits.startswith('208') or digits.startswith('521'):
            continue
        clean.append(p)
    return clean

def main():
    if len(sys.argv) < 2:
        src = os.path.join(SCRIPT_DIR, 'tmp', 'batch_individual_1020884_20260520_202144.json')
        print(f"Usage: {sys.argv[0]} <batch_individual_json> [--target \"Company Name\"] [--target-id NMLS_ID]")
        print(f"Using default: {src}")
    else:
        src = sys.argv[1]

    target = None
    if '--target' in sys.argv:
        idx = sys.argv.index('--target')
        if idx + 1 < len(sys.argv):
            target = sys.argv[idx + 1]
    target_nmls_id = ''
    if '--target-id' in sys.argv:
        idx = sys.argv.index('--target-id')
        if idx + 1 < len(sys.argv):
            target_nmls_id = sys.argv[idx + 1]

    results = load_results(src)
    if not results:
        print(f"No results found in {src}")
        sys.exit(1)

    if not target:
        from collections import Counter
        sponsors = [r.get('current_sponsor', '') for r in results if r.get('current_sponsor')]
        if sponsors:
            target = Counter(sponsors).most_common(1)[0][0]
            print(f"Auto-detected target: \"{target}\"")
        else:
            print("Could not determine target company. Pass --target or --target-id.")
            sys.exit(1)

    for r in results:
        if not r.get('url'):
            r['url'] = f"https://www.nmlsconsumeraccess.org/EntityDetails.aspx/INDIVIDUAL/{r['nmls_id']}"

    print(f"Loaded {len(results)} records")
    print(f"Target company: \"{target}\"")
    if target_nmls_id:
        print(f"Target NMLS ID: {target_nmls_id}")

    # Build normalized map for authorized entities cross-reference
    def build_auth_map(r):
        m = {}
        for a in r.get('authorized_entities', []):
            if a.get('company') and a.get('nmls_id'):
                m[normalize(a['company'])] = a['nmls_id']
        return m

    # Match
    verified = []
    unmatched = []
    for r in results:
        employment = r.get('employment', [])
        current_all = [e for e in employment if e.get('isCurrent')]

        seen = {}
        sponsor_details = []

        # Step 1: NMLS ID match (most reliable)
        nmls_matched = False
        if target_nmls_id:
            for a in r.get('authorized_entities', []):
                if a.get('nmls_id') == target_nmls_id:
                    nmls_matched = True
                    break

        # Step 2: Check ALL current employment entries for name match
        has_name_match = False
        if not nmls_matched:
            for e in current_all:
                if is_match(e.get('employer', ''), target):
                    has_name_match = True
                    break

        # Step 3: Check authorized_entities for name match
        has_auth_name_match = False
        if not nmls_matched and not has_name_match:
            for a in r.get('authorized_entities', []):
                if a.get('company') and is_match(a['company'], target):
                    has_auth_name_match = True
                    break

        # Build sponsor_details from all current employment
        for e in current_all:
            emp = e.get('employer', '')
            if emp and emp not in seen:
                seen[emp] = True
                sponsor_details.append({
                    'name': emp,
                    'position': e.get('position', ''),
                    'city': e.get('city', ''),
                    'state': e.get('state', ''),
                    'nmls_id': '',
                })

        # Add authorized entities for matching NMLS ID or name
        auth_map = build_auth_map(r)
        if nmls_matched or has_name_match or has_auth_name_match:
            seen_auth = set()
            for a in r.get('authorized_entities', []):
                if a.get('company') and a.get('company') not in seen_auth:
                    seen_auth.add(a['company'])
                    if not any(is_match(s['name'], a['company']) for s in sponsor_details):
                        sponsor_details.append({
                            'name': a['company'],
                            'position': '',
                            'city': '',
                            'state': '',
                            'nmls_id': a.get('nmls_id', ''),
                        })

        # Cross-reference with authorized entities for NMLS IDs
        for s in sponsor_details:
            nid = auth_map.get(normalize(s['name']))
            if nid:
                s['nmls_id'] = nid

        # Reorder: target-matching sponsors first
        matching = [s for s in sponsor_details if is_match(s['name'], target)]
        other = [s for s in sponsor_details if not is_match(s['name'], target)]
        ordered = matching + other

        current_sponsor_str = ' | '.join(s['name'] for s in ordered) if ordered else (r.get('current_sponsor', '') or '')
        matched = nmls_matched or has_name_match or has_auth_name_match or bool(matching)

        if matched:
            phones = clean_phones(r.get('phones', []))
            first = ordered[0]

            verified.append({
                'nmls_id': r['nmls_id'],
                'url': r.get('url', ''),
                'name': r.get('name', ''),
                'phone': phones[0] if phones else '',
                'all_phones': '; '.join(phones),
                'email': r.get('email', ''),
                'current_sponsor': current_sponsor_str,
                'sponsors': ordered,
                'current_position': first['position'],
                'city': first['city'],
                'state': first['state'],
            })
        else:
            unmatched.append(r)

    ts = os.path.splitext(os.path.basename(src))[0]

    # JSON output
    out_dir = os.path.join(SCRIPT_DIR, 'runs', 'individual')
    os.makedirs(out_dir, exist_ok=True)

    json_path = os.path.join(out_dir, f'{ts}_verified.json')
    with open(json_path, 'w') as f:
        json.dump({
            'target_company': target,
            'target_nmls_id': target_nmls_id,
            'total_mlos': len(results),
            'verified_count': len(verified),
            'unmatched_count': len(unmatched),
            'verified': verified,
            'unmatched': [
                {'nmls_id': r['nmls_id'], 'url': r.get('url',''), 'name': r.get('name',''), 'current_sponsor': r.get('current_sponsor',''), 'phones': r.get('phones',[])}
                for r in unmatched
            ]
        }, f, indent=2)
    print(f"JSON:  {json_path}  ({len(verified)} verified, {len(unmatched)} unmatched)")

    # CSV output
    csv_path = os.path.join(out_dir, f'{ts}_verified.csv')
    with open(csv_path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['NMLS_ID', 'URL', 'Name', 'Phone', 'All Phones', 'Email', 'Current Sponsor', 'Sponsor Position', 'Sponsor City', 'Sponsor State'])
        for v in verified:
            w.writerow([v['nmls_id'], v['url'], v['name'], v['phone'], v['all_phones'], v['email'],
                       v['current_sponsor'], v['current_position'], v['city'], v['state']])
    print(f"CSV:   {csv_path}  ({len(verified)} rows)")

    # Summary
    print(f"\n{'='*50}")
    print(f"VERIFIED: {len(verified)} / {len(results)}")
    print(f"{'='*50}")
    for v in verified:
        multi = f" [{len(v['sponsors'])} sponsors: {v['current_sponsor']}]" if len(v['sponsors']) > 1 else ''
        print(f"  {v['nmls_id']:7s} | {v['name']:30s} | {v['phone']:15s} | {v['current_position'][:20]:20s} | {v['city']}, {v['state']}{multi}")
        if len(v['sponsors']) > 1:
            for i, s in enumerate(v['sponsors'][1:], 2):
                sid = f" ({s['nmls_id']})" if s['nmls_id'] else ''
                print(f"         {'':30s} |   [{i}] {s['name']}{sid} | {s['position'][:20]:20s} | {s['city']}, {s['state']}")

    if unmatched:
        print(f"\nUNMATCHED ({len(unmatched)}):")
        for r in unmatched:
            p = r.get('phones', [])
            print(f"  {r['nmls_id']:7s} | {r.get('name',''):30s} | \"{r.get('current_sponsor','')}\"")

if __name__ == '__main__':
    main()
