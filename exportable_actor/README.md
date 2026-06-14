# NMLS MLO Scraper — Apify Actor

Scrapes NMLS Consumer Access for mortgage loan officer data including **phone numbers**.

## How It Works

1. Launches headless Chromium via Playwright with **Apify Residential Proxy** (bypasses Cloudflare)
2. Detects BotDetect CAPTCHA on the Turing Test page
3. Extracts CAPTCHA image via canvas `drawImage()` + `toDataURL()`
4. Sends to **2Captcha** `ImageToTextTask` for solving
5. Submits the form with the solved CAPTCHA text
6. Parses entity detail pages for: name, phone, email, sponsor company

## Usage

### Via Apify Console
1. Open the actor
2. Set input:
   - `mode`: `"company_mlos"` or `"individual"`
   - `nmlsIds`: e.g. `["1020884"]` (company) or `["2108081"]` (individual)
   - `twocaptchaApiKey`: your 2Captcha API key
   - `proxyConfiguration`: use Apify Residential proxy
3. Run

### Via API
```bash
curl -s -X POST "https://api.apify.com/v2/acts/{actorId}/runs?token=$APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "mode": "company_mlos",
    "nmlsIds": ["1020884"],
    "twocaptchaApiKey": "YOUR_2CAPTCHA_KEY",
    "proxyConfiguration": {
      "useApifyProxy": true,
      "apifyProxyGroups": ["RESIDENTIAL"]
    }
  }'
```

## Input Schema

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| mode | string | `"company_mlos"` | `"company_mlos"` or `"individual"` |
| nmlsIds | array | `["1020884"]` | Company or individual NMLS IDs |
| includePhones | boolean | `true` | Extract phone numbers |
| maxItems | integer | `100` | Max individuals to scrape (company mode) |
| twocaptchaApiKey | string | — | **Required.** 2Captcha API key |
| proxyConfiguration | object | Residential | Must use residential proxy |

## Prerequisites

- **Apify account** with Residential proxy access (paid plan)
- **2Captcha account** with API key (~$0.003 per CAPTCHA solve)
- **Apify API token** (for API access)

## Output

Returns an array of objects per MLO:
```json
{
  "nmls_id": "2108081",
  "legal_name": "MAVERICK AUSTIN GAMEZ",
  "phone": "(123) 456-7890",
  "phone_mobile": "(987) 654-3210",
  "email": "maverick@example.com",
  "sponsor": "i3 Lending Inc",
  "sponsor_company_id": "1020884",
  "source_url": "https://www.nmlsconsumeraccess.org/EntityDetails.aspx/INDIVIDUAL/2108081"
}
```

## Notes

- NMLS Consumer Access has **no public API** — this is the only way to get structured MLO data with phones
- The site uses **Cloudflare + BotDetect CAPTCHA** — residential proxy + 2Captcha are mandatory
- Each session needs 1 CAPTCHA solve. Subsequent page navigations within the same session don't trigger CAPTCHA
- Estimation: $0.05/run (Apify compute) + ~$0.003/run (2Captcha) = ~$0.053 per company scrape with up to 100 MLOs

## Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| 403 errors | Datacenter proxy blocked | Use `RESIDENTIAL` proxy group |
| "Image size < 100 bytes" from 2Captcha | Screenshot of CAPTCHA failed | Canvas `toDataURL` works, `screenshot()` does not |
| Empty results | NMLS site maintenance | Wait and retry |
| `pageFunctionTimeout` | CAPTCHA solving takes long | Set to 600s+ |
