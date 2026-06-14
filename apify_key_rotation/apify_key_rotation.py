"""
Apify key rotation engine — standalone, pipeline-agnostic.

Keys stored in local PostgreSQL (control.apify_keys) inside a Docker
Postgres container. Any project can import and use this module.

Selection:  fewest failures → least recently used → shuffle
Health:     tracked per-key, auto-disable after 3 consecutive failures
Refresh:    monthly (FREE $5 accounts reset ~30 days after signup)

Usage:
    from apify_key_rotation import load_keys, call_apify_with_rotation

    results, key = call_apify_with_rotation("actor-id", {"key": "val"})
"""

import json
import logging
import os
import random
import subprocess
import tempfile
from dataclasses import dataclass

import httpx

logger = logging.getLogger("apify_key_rotation")

# --- DB config (override via env vars) ---
_DB_CONTAINER = os.getenv("APIFY_DB_CONTAINER", "postgres")
_DB_USER = os.getenv("APIFY_DB_USER", "leadhunter")
_DB_NAME = os.getenv("APIFY_DB_NAME", "cold_outreach_leads")

APIFY_USER_URL = "https://api.apify.com/v2/users/me"
APIFY_ACTOR_BASE = "https://api.apify.com/v2/acts"


@dataclass
class ApifyKey:
    name: str
    token: str
    proxy_url: str | None = None
    active: bool = True
    healthy: bool = True
    consecutive_failures: int = 0
    monthly_spend_usd: float = 0.0
    last_used_at: str | None = None
    last_success_at: str | None = None
    last_error_at: str | None = None
    last_error_msg: str | None = None
    last_http_status: int | None = None
    total_calls: int = 0
    total_failures: int = 0
    profile_name: str | None = None
    notes: str | None = None

    @property
    def token_tail(self) -> str:
        return self.token[-6:] if self.token and len(self.token) > 6 else (self.token or "?")


def _psql(sql: str) -> list[dict]:
    json_sql = f"SELECT json_agg(t) FROM ({sql.rstrip(';')}) t;"
    with tempfile.NamedTemporaryFile(mode="w", suffix=".sql", delete=True) as f:
        f.write(json_sql)
        f.flush()
        cmd = (
            f"docker exec -i {_DB_CONTAINER} psql -U {_DB_USER} -d {_DB_NAME} "
            f"-t -A < {f.name}"
        )
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
    if result.returncode != 0:
        logger.error("psql query error: %s", result.stderr.strip())
        return []
    raw = result.stdout.strip()
    if not raw or raw == "(0 rows)":
        return []
    try:
        rows = json.loads(raw)
        return rows if rows is not None else []
    except json.JSONDecodeError:
        logger.error("psql json parse error: %s", raw[:200])
        return []


def _psql_exec(sql: str) -> bool:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".sql", delete=True) as f:
        f.write(sql)
        f.flush()
        cmd = (
            f"docker exec -i {_DB_CONTAINER} psql -U {_DB_USER} -d {_DB_NAME} "
            f"< {f.name}"
        )
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
        if result.returncode != 0:
            logger.error("psql exec error: %s", result.stderr.strip())
            return False
        return True


def load_keys(active_only: bool = True, healthy_only: bool = True) -> list[ApifyKey]:
    """Load keys from DB ordered by fewest failures then least recently used."""
    where_bits = []
    if active_only:
        where_bits.append("active = TRUE")
    if healthy_only:
        where_bits.append("healthy = TRUE")
    where = " AND ".join(where_bits) if where_bits else "TRUE"

    sql = (
        f"SELECT key_name, api_token, proxy_url, active, healthy, "
        f"consecutive_failures, monthly_spend_usd, last_used_at, "
        f"last_success_at, last_error_at, last_error_msg, last_http_status, "
        f"total_calls, total_failures, profile_name, notes "
        f"FROM control.apify_keys "
        f"WHERE {where} "
        f"ORDER BY consecutive_failures ASC, last_used_at ASC NULLS FIRST"
    )
    rows = _psql(sql)
    keys = []
    for r in rows:
        active_val = r.get("active")
        healthy_val = r.get("healthy")
        keys.append(ApifyKey(
            name=r.get("key_name") or "",
            token=r.get("api_token") or "",
            proxy_url=r.get("proxy_url") or None,
            active=bool(active_val) if active_val is not None else True,
            healthy=bool(healthy_val) if healthy_val is not None else True,
            consecutive_failures=int(r.get("consecutive_failures") or 0),
            monthly_spend_usd=float(r.get("monthly_spend_usd") or 0),
            last_used_at=r.get("last_used_at"),
            last_success_at=r.get("last_success_at"),
            last_error_at=r.get("last_error_at"),
            last_error_msg=r.get("last_error_msg"),
            last_http_status=int(r["last_http_status"]) if r.get("last_http_status") is not None else None,
            total_calls=int(r.get("total_calls") or 0),
            total_failures=int(r.get("total_failures") or 0),
            profile_name=r.get("profile_name"),
            notes=r.get("notes"),
        ))
    return keys


def update_key_health(key_name: str, success: bool,
                      http_status: int | None = None,
                      error_msg: str | None = None,
                      cost_usd: float | None = None):
    """Update key health in DB after an actor call."""
    now = "NOW() AT TIME ZONE 'utc'"
    safe_name = key_name.replace("'", "''")
    if success:
        sql = (
            f"UPDATE control.apify_keys SET "
            f"consecutive_failures = 0, "
            f"last_success_at = {now}, "
            f"last_used_at = {now}, "
            f"last_http_status = {http_status or 'NULL'}, "
            f"total_calls = total_calls + 1, "
            f"updated_at = {now}"
        )
        if cost_usd is not None:
            sql += f", monthly_spend_usd = monthly_spend_usd + {cost_usd}"
        sql += f" WHERE key_name = '{safe_name}';"
    else:
        safe_err = (error_msg or "")[:500].replace("'", "''")
        sql = (
            f"UPDATE control.apify_keys SET "
            f"consecutive_failures = consecutive_failures + 1, "
            f"total_failures = total_failures + 1, "
            f"total_calls = total_calls + 1, "
            f"last_error_at = {now}, "
            f"last_used_at = {now}, "
            f"last_error_msg = '{safe_err}', "
            f"last_http_status = {http_status or 'NULL'}, "
            f"healthy = CASE WHEN consecutive_failures + 1 >= 3 THEN FALSE ELSE healthy END, "
            f"updated_at = {now} "
            f"WHERE key_name = '{safe_name}';"
        )
    _psql_exec(sql)


def check_key_health(key: ApifyKey) -> dict:
    """Call Apify /v2/users/me to verify the key is alive."""
    try:
        resp = httpx.get(
            APIFY_USER_URL,
            headers={"Authorization": f"Bearer {key.token}"},
            timeout=15.0,
        )
        if resp.status_code == 200:
            data = resp.json().get("data", {})
            plan = data.get("plan") or {}
            limit = plan.get("monthlyUsageCreditsUsd", 0) or 0
            return {
                "status": "ok",
                "http_status": 200,
                "username": data.get("username", ""),
                "plan": plan.get("id", ""),
                "credit_usd": limit,
                "profile": (data.get("profile") or {}).get("name", ""),
            }
        return {
            "status": "error",
            "http_status": resp.status_code,
            "error": resp.text[:200],
        }
    except Exception as e:
        return {"status": "error", "http_status": None, "error": str(e)[:200]}


def check_all_keys() -> list[dict]:
    """Check health of all keys in the DB. Returns list of status dicts."""
    keys = load_keys(active_only=False, healthy_only=False)
    results = []
    for k in keys:
        health = check_key_health(k)
        results.append({
            "name": k.name,
            "active": k.active,
            "healthy": k.healthy,
            "token_tail": k.token_tail,
            **health,
        })
    return results


def get_next_key(keys: list[ApifyKey], batch_idx: int = 0) -> ApifyKey:
    """Round-robin over a shuffled list of keys."""
    if not keys:
        raise RuntimeError("No Apify keys available")
    return keys[batch_idx % len(keys)]


def call_apify_with_rotation(
    actor_id: str,
    body: dict,
    keys: list[ApifyKey] | None = None,
    max_attempts: int = 3,
    timeout_secs: float = 300.0,
) -> tuple[list[dict], ApifyKey | None]:
    """
    Call an Apify actor with automatic key rotation and retry.

    Args:
        actor_id: e.g. "valig/indeed-jobs-scraper"
        body: JSON payload to POST to the actor
        keys: optional pre-loaded key list (otherwise loads from DB)
        max_attempts: retry count (each attempt may use a different key)
        timeout_secs: per-request timeout

    Returns:
        (raw_dataset_items, key_used)

    Raises:
        RuntimeError if all attempts fail.
    """
    if keys is None:
        keys = load_keys()
    if not keys:
        raise RuntimeError("No Apify keys available for rotation")

    random.shuffle(keys)
    actor_url = f"{APIFY_ACTOR_BASE}/{actor_id}/run-sync-get-dataset-items"

    last_error = None
    for attempt in range(max_attempts):
        key = get_next_key(keys, attempt)
        logger.info("Attempt %d/%d: key=%s (...%s) proxy=%s",
                     attempt + 1, max_attempts, key.name, key.token_tail,
                     key.proxy_url or "none")

        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {key.token}",
        }

        try:
            proxy = key.proxy_url or None
            with httpx.Client(proxy=proxy, timeout=timeout_secs) as client:
                resp = client.post(actor_url, headers=headers, json=body)

            if resp.status_code >= 300:
                error_text = resp.text[:500]
                logger.warning("Key %s → HTTP %d: %s",
                               key.name, resp.status_code, error_text[:100])
                update_key_health(key.name, success=False,
                                  http_status=resp.status_code,
                                  error_msg=error_text)
                last_error = f"HTTP {resp.status_code}: {error_text}"
                continue

            raw = resp.json()
            if not isinstance(raw, list):
                error_msg = f"Expected list, got {type(raw).__name__}"
                logger.warning("Key %s → %s", key.name, error_msg)
                update_key_health(key.name, success=False,
                                  http_status=resp.status_code,
                                  error_msg=error_msg)
                last_error = error_msg
                continue

            logger.info("Key %s → %d results", key.name, len(raw))
            update_key_health(key.name, success=True, http_status=resp.status_code)
            return raw, key

        except Exception as e:
            logger.warning("Key %s → Exception: %s", key.name, e)
            update_key_health(key.name, success=False, error_msg=str(e))
            last_error = str(e)

    raise RuntimeError(f"All {max_attempts} attempts failed. Last error: {last_error}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "check":
        for r in check_all_keys():
            status = "✅" if r["status"] == "ok" else "❌"
            print(f"{status} {r['name']:20s}  {r['status']:5s}  "
                  f"active={r['active']}  healthy={r['healthy']}  "
                  f"${r.get('credit_usd',0)}/mo  "
                  f"user={r.get('username','?')}")
    elif len(sys.argv) > 2:
        actor_id = sys.argv[1]
        body = json.loads(sys.argv[2])
        results, key = call_apify_with_rotation(actor_id, body)
        print(json.dumps(results, indent=2, default=str))
    else:
        print("Usage:")
        print("  python apify_key_rotation.py check")
        print("  python apify_key_rotation.py <actor_id> '<json_body>'")
