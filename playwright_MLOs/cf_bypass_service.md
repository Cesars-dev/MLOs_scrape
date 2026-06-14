# Cloudflare / CAPTCHA Bypass — Service Reference

> Source pipeline: Indeed Auto-Apply (indeed-pipeline)
> Extracted for standalone replication.

---

## Service: 2Captcha (primary) + Gemini Vision (fallback)

**Two challenge types solved:**
1. **Cloudflare Turnstile** — `_solve_cf_2captcha()` then `_solve_cf()` Gemini fallback
2. **Google reCAPTCHA v2** — `recaptcha.py` / `solve_recaptcha()`

---

## 1. API Keys

| Variable | Value |
|----------|-------|
| `TWOCAPTCHA_API_KEY` | `d5235f5ab64d4f4fa8124cf4a174ba99` |
| `GEMINI_API_KEY` | in `.env` (used for fallback) |

Set in `.env`, loaded via `python-dotenv`:

```python
from dotenv import load_dotenv
load_dotenv("/path/to/.env", override=True)
TWOCAPTCHA_API_KEY = os.getenv("TWOCAPTCHA_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
```

---

## 2. Dependencies

```
httpx
google-genai
```

2Captcha uses `httpx.AsyncClient`. Gemini uses `google.genai`.

---

## 3. Cloudflare Turnstile — Primary: 2Captcha

### Flow

```
1. Detect Turnstile on page  →  _is_cf(page)
2. Extract sitekey           →  page.evaluate() DOM scan + iframe URL scan
3. Intercept extra params    →  cData, chlPageData, action from DOM
4. POST /createTask          →  api.2captcha.com
5. Poll /getTaskResult       →  every 5s, max 2min
6. Inject token              →  set cf-turnstile-response + fire callbacks
7. Verify                    →  _is_cf() returns False
```

### Step 2: Sitekey extraction (3 methods)

```javascript
// Method 1: data-sitekey attribute
const el = document.querySelector('[data-sitekey]');
if (el) return el.getAttribute('data-sitekey');

// Method 2: inline script regex
const html = document.documentElement.innerHTML;
const m = html.match(/sitekey['"]?\s*[:=]\s*['"]([0-9x][A-Za-z0-9_-]{20,})['"]/);
if (m) return m[1];

// Method 3: iframe URL parameter
// from frame.url matching r'\?.*k=([^&]+)'
```

### Step 3: Intercept extra params (CF Challenge pages)

```javascript
const html = document.documentElement.innerHTML;
const params = {};
let m = html.match(/cData['"]?\s*[:=]\s*['"]([^'"]+)['"]/);
if (m) params.data = m[1];
m = html.match(/chlPageData['"]?\s*[:=]\s*['"]([^'"]+)['"]/);
if (m) params.pagedata = m[1];
m = html.match(/action['"]?\s*[:=]\s*['"](managed|interactive)['"]/);
if (m) params.action = m[1];
```

### Step 4: POST /createTask

**Endpoint:** `https://api.2captcha.com/createTask`

**Request body:**

```json
{
  "clientKey": "TWOCAPTCHA_API_KEY",
  "task": {
    "type": "TurnstileTaskProxyless",
    "websiteURL": "<page.url>",
    "websiteKey": "<sitekey>",
    "data": "<cData if present>",
    "pagedata": "<chlPageData if present>",
    "action": "<managed|interactive if present>"
  }
}
```

**Response (success):**

```json
{
  "errorId": 0,
  "taskId": 12345678
}
```

**Response (error):**

```json
{
  "errorId": 1,
  "errorDescription": "ERROR_MSG"
}
```

### Step 5: Poll /getTaskResult

**Wait 10s before first poll, then every 5s for up to 2min.**

**Endpoint:** `https://api.2captcha.com/getTaskResult`

**Request body:**

```json
{
  "clientKey": "TWOCAPTCHA_API_KEY",
  "taskId": 12345678
}
```

**Response (ready):**

```json
{
  "status": "ready",
  "solution": {
    "token": "<turnstile_token_string>",
    "user_agent": "Mozilla/5.0 ...",
    "type": "turnstile"
  }
}
```

**Response (processing):**

```json
{
  "status": "processing"
}
```

### Step 6: Inject token

```javascript
// Set hidden inputs
const inputs = document.querySelectorAll(
  '[name="cf-turnstile-response"], [name="g-recaptcha-response"]'
);
inputs.forEach(el => {
  const setter = Object.getOwnPropertyDescriptor(
    HTMLTextAreaElement.prototype, 'value'
  )?.set || Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype, 'value'
  )?.set;
  if (setter) setter.call(el, token);
  else el.value = token;
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
});

// Fire callbacks
if (typeof window.tsCallback === 'function') {
  window.tsCallback(token);
}

// Try turnstile internals + form submit
if (window.turnstile) {
  const form = document.querySelector('#challenge-form, form');
  if (form) form.submit();
}
```

Wait 4s, then verify `_is_cf()`. If still present, try `form.submit()`.

### Full code location

`src/playwright_indeed.py:1007-1162` — `_solve_cf_2captcha()`

---

## 4. Cloudflare Turnstile — Fallback: Gemini Vision

**Used when:** 2Captcha key missing or 2Captcha returned failure.

### Flow

```
1. Screenshot page  (JPEG, quality 80)
2. Send image + prompt to Gemini
3. Parse JSON response → action + coordinates
4. Bezier mouse move → click | wait | fallback to iframe click
5. Retry up to 3 times
```

### Prompt sent to Gemini

```
You are looking at a Cloudflare Turnstile verification page.

Your ONLY job: find the checkbox/button to verify you are human.

Look for:
- A checkbox with text like "Verify you are human" or "I'm not a robot"  
- A button that says "Verify" or similar
- The Turnstile widget (usually a small box with a checkbox)

If you see such an element, respond with EXACTLY:
{"action": "click", "x": <center_x>, "y": <center_y>}

Where x,y are the pixel coordinates of the CENTER of the checkbox/button.

If the page shows "Verifying..." or is already processing, respond:
{"action": "wait"}

If you don't see any Turnstile/verification element, respond:
{"action": "none"}

Respond with ONLY the JSON, nothing else.
```

### JSON response format (from Gemini)

```json
{"action": "click", "x": 450, "y": 320}
{"action": "wait"}
{"action": "none"}
```

### Action dispatch

- **click** → Bezier mouse move from random start (100-400, 100-300) to (x,y) over 20-35 steps, then click
- **wait** → sleep 5s
- **none** → fall back to `_bypass_cf()` (iframe click)

### Full code location

`src/playwright_indeed.py:891-1004` — `_solve_cf()`

---

## 5. Cloudflare Detection

### `_is_cf(page)` — detects any CF challenge

```javascript
// Title check
const title = document.title.toLowerCase();
// matches: "just a moment", "attention required", "security check",
//          "additional verification", "verify you are human"

// Script src check
const scripts = [...document.querySelectorAll('script[src]')].map(s => s.src);
scripts.some(u =>
  u.includes('challenges.cloudflare.com') ||
  u.includes('cdn-cgi/challenge-platform') ||
  u.includes('turnstile/v0/api.js')
);
```

### `_bypass_cf(page)` — legacy iframe click

Finds iframe matching selectors:
```
iframe[src*='challenges.cloudflare.com']
iframe[src*='turnstile']
iframe[id*='cf-']
iframe[class*='cf-']
iframe[title*='challenge']
```

Then Bezier-moves to center and clicks. Retries up to 8 times, reloading every 3. Used as secondary fallback when Gemini returns "none".

---

## 6. Google reCAPTCHA v2 — 2Captcha

### Flow

```
1. Detect reCAPTCHA  →  has_recaptcha(page)
2. Extract sitekey   →  3 methods (data-sitekey → iframe src → script regex)
3. GET /in.php       →  2captcha.com (legacy API)
4. Poll /res.php     →  every 5s, first at 12s, max 2min
5. Inject token      →  set g-recaptcha-response + fire all callbacks
6. Verify acceptance →  grecaptcha.getResponse() or submit button enabled
```

### Step 3: GET /in.php

```
https://2captcha.com/in.php?key=TWOCAPTCHA_API_KEY&method=userrecaptcha&googlekey=<sitekey>&pageurl=<page.url>&json=1
```

**Response (submitted):**
```json
{"status": 1, "request": 12345678}
```

**Response (error):**
```json
{"status": 0, "request": "ERROR_MSG"}
```

### Step 4: Poll /res.php

```
https://2captcha.com/res.php?key=TWOCAPTCHA_API_KEY&action=get&id=12345678&json=1
```

**Response (ready):**
```json
{"status": 1, "request": "<recaptcha_token_string>"}
```

**Response (not ready):**
```json
{"status": 0, "request": "CAPCHA_NOT_READY"}
```

### Step 5: Inject token

```javascript
// Set hidden textarea with native setter (React/Angular safe)
const ta = document.getElementById('g-recaptcha-response');
if (ta) {
  const setter = Object.getOwnPropertyDescriptor(
    HTMLTextAreaElement.prototype, 'value'
  ).set;
  setter.call(ta, token);
  ta.style.display = 'block';
  ta.dispatchEvent(new Event('input',  { bubbles: true }));
  ta.dispatchEvent(new Event('change', { bubbles: true }));
}

// Fire named data-callback
const div = document.querySelector('.g-recaptcha[data-callback], [data-callback]');
if (div) {
  const cbName = div.getAttribute('data-callback');
  if (typeof window[cbName] === 'function') {
    window[cbName](token);
  }
}

// Walk ___grecaptcha_cfg.clients for callback
Object.values(window.___grecaptcha_cfg?.clients || {}).forEach(walk);
```

### Full code location

`src/smartapply/recaptcha.py` — entire file (187 lines)

---

## 7. Orchestration

In `playwright_indeed.py`, the entry points that call the solvers:

```
apply_to_job() → when CF detected → _solve_cf(page, debug_dir)
apply_to_job() → when reCAPTCHA detected → _solve_recaptcha(page)
```

Called at lines 1479, 1491, 1560 during the apply flow when the page loads a job or navigates mid-apply.

---

## 8. Replication checklist

To copy this into another pipeline:

1. Add `TWOCAPTCHA_API_KEY` and `GEMINI_API_KEY` to `.env`
2. Install deps: `pip install httpx google-genai python-dotenv`
3. Copy the following functions from `playwright_indeed.py`:
   - `_is_cf()` (lines 791-811)
   - `_bypass_cf()` (lines 814-888)
   - `_solve_cf()` (lines 891-1004)
   - `_solve_cf_2captcha()` (lines 1007-1162)
4. Copy `recaptcha.py` entirely
5. Call `_solve_cf(page)` when CF detected, `solve_recaptcha(page)` when reCAPTCHA detected