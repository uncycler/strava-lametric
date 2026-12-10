# strava-lametric

Shows your Strava stats on a LaMetric Time. A Cloudflare **Python** Worker serves
a LaMetric *poll* indicator app.

Frames, in order:

| Frame | Example |
|---|---|
| YTD run distance | 🏃 `1235km` |
| YTD ride distance | 🚲 `4321km` |
| Last activity | 🏃 `Today 10.2km 5:11/km` (runs: pace, rides: km/h, swims: /100m) |
| This week (Mon→now) | 📅 `50.2km 2x` |
| This week, per day | bar chart Mon..Sun (km) |

Strava data is cached in KV for 10 minutes. One refresh costs 2 API calls, which
stays well under Strava's rate limits. If Strava errors, the Worker serves the
last cached data instead.

## How it works

```
LaMetric ──poll──▶ Worker /frames?key=… ──(cache miss)──▶ Strava API
                         │                                   ▲
                         └── KV: tokens + cache ── refresh ──┘
```

The Worker runs the Strava OAuth flow itself and stores the refresh token in KV.
LaMetric only needs a URL that includes a secret `APP_KEY`. This setup serves a
single athlete: yours.

## Setup

### 1. Strava API application
At https://www.strava.com/settings/api, create an app. Set
**Authorization Callback Domain** to your Worker host, for example
`lametric-strava.<your-subdomain>.workers.dev`. Note the Client ID and Client Secret.

### 2. Deploy the Worker
Requires [uv](https://docs.astral.sh/uv/) and Node.js.

```sh
uv sync
uv run pywrangler login
uv run pywrangler kv namespace create KV        # paste the id into wrangler.toml
# put your STRAVA_CLIENT_ID in wrangler.toml [vars]
uv run pywrangler secret put STRAVA_CLIENT_SECRET
uv run pywrangler secret put APP_KEY            # e.g. output of: python -c "import secrets;print(secrets.token_urlsafe(24))"
uv run pywrangler deploy
```

### 3. Connect Strava
Open `https://<worker-host>/auth?key=<APP_KEY>` in a browser and approve access.

Check the result with `curl "https://<worker-host>/frames?key=<APP_KEY>"`.

### 4. LaMetric app
1. On https://developer.lametric.com, create an **Indicator app**.
2. Add frames to match the output above. This sets the preview only; the poll
   response replaces it. Use name and text frames plus one chart frame.
3. Communication type: **Poll**. URL: `https://<worker-host>/frames?key=<APP_KEY>`,
   poll frequency 5–15 min, data format *Predefined (LaMetric format)*.
4. Publish it as a **private** app and install it on your device from the LaMetric
   phone app.

## Query options

| Param | Default | Meaning |
|---|---|---|
| `sports` | `run,ride` | YTD frames to show, any of `run,ride,swim` |
| `last` | `1` | last-activity frame |
| `week` | `1` | this-week total frame |
| `chart` | `1` | this-week daily bar chart |
| `refresh` | `0` | bypass the 10-minute cache |

## Development

```sh
uv run pytest                                   # unit tests for frame building
cp .dev.vars.example .dev.vars                  # local secrets
uv run pywrangler dev                           # http://127.0.0.1:8787
```

Icons come from the LaMetric gallery: Strava `1240`, Runner `1253`, Bicycle `1139`,
Calendar `66`. To change them, edit `src/frames.py`.
