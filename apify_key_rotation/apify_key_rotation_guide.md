# Apify Key Rotation — Central Guide

## Database

**All keys live in a single local PostgreSQL instance** shared across projects.

| Setting | Value |
|---------|-------|
| Host | `localhost` (Docker container: `postgres`) |
| Port | `5432` |
| Database | `cold_outreach_leads` |
| User | `leadhunter` |
| Schema | `control` |
| Table | `apify_keys` |

Connect:
```bash
docker exec -it postgres psql -U leadhunter -d cold_outreach_leads
```

## Key Inventory (10 keys, 6 alive)

| # | Key Name | Status | Plan | Spent (total) | Last Used |
|---|----------|--------|------|---------------|-----------|
| 1 | nimble | ✅ ALIVE | FREE $5/mo | $0.01 | Apr 12 |
| 2 | gabriela | ❌ QUOTA EXCEEDED | FREE $5/mo | $0.23 | Apr 12 |
| 3 | angel | ❌ QUOTA EXCEEDED | FREE $5/mo | $0.32 | Apr 12 |
| 4 | abraham | ❌ QUOTA + INVALID CREDENTIALS | FREE $5/mo | $0.79 | May 9 |
| 5 | oswaldo | ✅ ALIVE | FREE $5/mo | $0.41 | Apr 12 |
| 6 | alejandra_lizete | ❌ QUOTA EXCEEDED | FREE $5/mo | $0.70 | Apr 12 |
| 7 | jorge_limon | ✅ ALIVE | FREE $5/mo | $0.33 | Mar 30 |
| 8 | hvac_leads | ✅ ALIVE | FREE $5/mo | $0.14 | Apr 9 |
| 9 | ericksson | ✅ ALIVE | FREE $5/mo | $0.43 | Apr 3 |
| 10 | alis | ✅ ALIVE | FREE $5/mo | $0.60 | May 9 |

**Active pool:** 6 keys × $5 = **$30/mo** available. Exhausted keys reset ~30 days from signup (March dates → expect reset ~late May / early June).

## Schema

All metadata lives in `control.apify_keys`:

```sql
CREATE TABLE control.apify_keys (
    id                    SERIAL PRIMARY KEY,
    key_name              TEXT NOT NULL UNIQUE,
    api_token             TEXT NOT NULL,
    proxy_url             TEXT,
    proxy_ip              TEXT,
    proxy_port            INTEGER,
    proxy_type            TEXT DEFAULT 'datacenter',
    proxy_username        TEXT,
    profile_name          TEXT,
    active                BOOLEAN DEFAULT TRUE,
    healthy               BOOLEAN DEFAULT TRUE,
    last_used_at          TIMESTAMPTZ,
    last_success_at       TIMESTAMPTZ,
    last_error_at         TIMESTAMPTZ,
    last_error_msg        TEXT,
    last_http_status      INTEGER,
    consecutive_failures  INTEGER DEFAULT 0,
    total_calls           INTEGER DEFAULT 0,
    total_failures        INTEGER DEFAULT 0,
    monthly_spend_usd     REAL DEFAULT 0,
    notes                 TEXT,
    created_at            TIMESTAMPTZ DEFAULT NOW(),
    updated_at            TIMESTAMPTZ DEFAULT NOW()
);
```

## Rotation Logic

1. **Load** — keys from DB ordered by `consecutive_failures ASC, last_used_at ASC NULLS FIRST`
2. **Shuffle** — randomize starting key so the same key doesn't always absorb the first batch
3. **Round-robin** — `key = keys[batch_idx % len(keys)]`
4. **Health tracking** — after every call:
   - Success → reset `consecutive_failures = 0`
   - Failure → `consecutive_failures += 1`
   - 3+ consecutive failures → `healthy = FALSE` (auto-drops from rotation)
5. **Monthly refresh** — all FREE $5 accounts reset ~30 days after signup; re-run health checks

## Reusable Rotation Engine

A **standalone, pipeline-agnostic Python module** lives at the project root:

```
/home/julio/projects/apify_key_rotation.py
```

Any project can import it directly:

```python
import sys
sys.path.insert(0, "/home/julio/projects")
from apify_key_rotation import load_keys, call_apify_with_rotation
```

Or run it standalone:
```bash
# Check all keys
python /home/julio/projects/apify_key_rotation.py check

# Call an actor with rotation
python /home/julio/projects/apify_key_rotation.py valig/indeed-jobs-scraper '{"title":"engineer","location":"US","limit":10}'
```

The original (identical logic, project-specific) also exists at:

```
Indeed_proposal_gen/execution/utils/apify_keys.py
```

It exposes a clean API that **any pipeline** can use:

### Quick usage — full rotation with retry

```python
from execution.utils.apify_keys import load_keys, call_apify_with_rotation

actor_id = "valig/indeed-jobs-scraper"
body = {"title": "software engineer", "location": "US", "limit": 50}

results, key_used = call_apify_with_rotation(actor_id, body)
```

This handles: DB loading → shuffle → round-robin → retry on failure (up to 3 attempts, auto-rotates keys) → health updates.

### Manual usage — lower-level control

```python
from execution.utils.apify_keys import load_keys, get_next_key, update_key_health
import httpx

keys = load_keys()                         # active + healthy only
key = get_next_key(keys, batch_idx=0)      # round-robin selector

resp = httpx.post(
    "https://api.apify.com/v2/acts/<actor-id>/run-sync-get-dataset-items",
    headers={"Authorization": f"Bearer {key.token}"},
    json={...},
    timeout=300,
)

if resp.status_code < 300:
    update_key_health(key.name, success=True, http_status=resp.status_code)
else:
    update_key_health(key.name, success=False, http_status=resp.status_code, error_msg=resp.text[:500])
```

### Health check (probe all keys)

```python
from execution.utils.apify_keys import check_all_keys

for result in check_all_keys():
    print(result["name"], result["status"], result.get("credit_usd"))
```

### CLI override (pin a single key)

```bash
# The pipeline's --apify-key flag bypasses rotation entirely
python run_pipeline.py --apify-key angel
```

### Adding a new key — no code changes needed

```sql
INSERT INTO control.apify_keys (key_name, api_token, proxy_url)
VALUES ('new_key', 'apify_api_...', 'socks5://user:pass@ip:port');
```

The rotation engine auto-picks up new keys — zero code changes.

## Prerequisites

The rotation engine assumes:
- Docker container `postgres` running with DB `cold_outreach_leads`
- Table `control.apify_keys` with the schema above
- Python packages: `httpx`

## Projects Using This

| Project | Uses Rotation Engine | Pipeline Entry |
|---------|---------------------|---------------|
| `Indeed_proposal_gen/` | ✅ Yes (`execution/utils/apify_keys.py`) | `main.py` |
| `cold_social_media_outreach/` | ✅ Yes (own `_load_apify_keys_from_db()` in `execution/scraper.py`) | `run_pipeline.py` |

Both projects share the **same** `control.apify_keys` table — keys and health tracking are unified.
