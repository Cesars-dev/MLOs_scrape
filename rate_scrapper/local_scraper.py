#!/usr/bin/env python3
"""Local HTTP scraper — replaces Apify actor for rate.com.

Fetches URLs directly with urllib, returns data in the same format as
the Apify actor so that all downstream parsers work unchanged.

Usage:
    from local_scraper import fetch_url
    data = fetch_url("https://www.rate.com/loan-officers/ca")
"""

import json
import time
import urllib.request
import urllib.error


_LAST_FETCH_AT: float = 0.0
_MIN_INTERVAL = 10.0
_REQUEST_COUNT: int = 0
_BIG_PAUSE_EVERY: int = 50
_BIG_PAUSE_SECONDS: int = 60


def _wait_interval():
    global _LAST_FETCH_AT, _REQUEST_COUNT
    elapsed = time.time() - _LAST_FETCH_AT
    if elapsed < _MIN_INTERVAL:
        wait = _MIN_INTERVAL - elapsed
        print(f"  Waiting {wait:.1f}s before next request...")
        time.sleep(wait)
    _LAST_FETCH_AT = time.time()

    _REQUEST_COUNT += 1
    if _REQUEST_COUNT % _BIG_PAUSE_EVERY == 0:
        print(f"  --- Big pause: {_BIG_PAUSE_SECONDS}s after {_REQUEST_COUNT} requests ---")
        time.sleep(_BIG_PAUSE_SECONDS)
        _LAST_FETCH_AT = time.time()


def fetch_url(url, label="scrape", max_retries=3):
    """Fetch a URL via HTTP GET with rate limiting + retries.

    Retries on 429 (rate limit), 5xx, and network/timeout errors with
    exponential backoff (2s, 4s, 8s). Returns after first success.

    Returns [{"uid": label, "url": url, "html": "..."}] or None on failure.
    """
    if not url:
        print("  No URL provided")
        return None

    headers = {
        'User-Agent': (
            'Mozilla/5.0 (X11; Linux x86_64) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/120.0.0.0 Safari/537.36'
        ),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.5',
    }

    for attempt in range(1, max_retries + 1):
        _wait_interval()
        req = urllib.request.Request(url, headers=headers)
        t0 = time.time()

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                html = resp.read().decode('utf-8', errors='replace')
            elapsed = time.time() - t0
            print(f"  Fetched: {url} ({len(html)} bytes in {elapsed:.1f}s)")
            return [{"uid": label, "url": url, "html": html}]

        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8', errors='replace')[:200]
            elapsed = time.time() - t0
            retryable = e.code in (429, 500, 502, 503, 504)
            if retryable and attempt < max_retries:
                backoff = 2 ** attempt
                print(f"  HTTP {e.code} (attempt {attempt}/{max_retries}) — retrying in {backoff}s...")
                time.sleep(backoff)
                continue
            print(f"  HTTP {e.code} for {url} after {elapsed:.1f}s: {body}")
            return None

        except Exception as e:
            elapsed = time.time() - t0
            retryable = isinstance(e, (urllib.error.URLError, ConnectionError, TimeoutError))
            if retryable and attempt < max_retries:
                backoff = 2 ** attempt
                print(f"  {type(e).__name__} (attempt {attempt}/{max_retries}) — retrying in {backoff}s...")
                time.sleep(backoff)
                continue
            print(f"  Error fetching {url} after {elapsed:.1f}s: {e}")
            return None

    print(f"  All {max_retries} attempts failed for {url}")
    return None
