"""Cloudflare Python Worker: Strava -> LaMetric Time indicator app (poll).

Routes
  GET /auth?key=APP_KEY       start Strava OAuth (links your Strava account)
  GET /callback               Strava OAuth redirect target
  GET /frames?key=APP_KEY     LaMetric poll URL (returns frames JSON)
      optional: sports=run,ride,swim  last=0  week=0  chart=0  refresh=1
"""

import hmac
import json
import time
from urllib.parse import parse_qs, urlencode, urlparse

from workers import Response, WorkerEntrypoint, fetch

from frames import build_frames, message_frames

STRAVA = "https://www.strava.com"
CACHE_TTL = 600  # seconds; keeps us far below Strava's rate limits
TOKENS_KEY = "tokens"
CACHE_KEY = "cache"


def _str(v):
    # KV.get() returns JS null for missing keys, which is not None in Pyodide.
    return v if isinstance(v, str) else None


def _flag(q, name, default=True):
    v = q.get(name)
    if v is None:
        return default
    return v.lower() not in ("0", "false", "no", "off")


def _json(data, status=200):
    return Response(
        json.dumps(data),
        status=status,
        headers={"Content-Type": "application/json", "Cache-Control": "no-store"},
    )


def _html(text, status=200):
    body = f"<!doctype html><meta charset=utf-8><body style='font-family:sans-serif'><p>{text}</p>"
    return Response(body, status=status, headers={"Content-Type": "text/html"})


class StravaError(Exception):
    pass


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        url = urlparse(request.url)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = url.path.rstrip("/") or "/"
        origin = f"{url.scheme}://{url.netloc}"

        missing = [n for n in ("APP_KEY", "STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET")
                   if not _str(getattr(self.env, n, None)) or getattr(self.env, n) == "REPLACE_ME"]
        if missing:
            print(f"Missing configuration: {', '.join(missing)}")
            return _json(message_frames("Not configured"), 503)

        if path == "/frames":
            if not self._authorized(q.get("key")):
                return _json(message_frames("Bad key"), 403)
            return await self.frames(q)
        if path == "/auth":
            if not self._authorized(q.get("key")):
                return _html("Forbidden", 403)
            return self.auth_redirect(origin, q["key"])
        if path == "/callback":
            return await self.callback(origin, q)
        return _html("LaMetric Strava app. Nothing to see here.", 404)

    # ---------------------------------------------------------------- auth

    def _authorized(self, key):
        expected = str(self.env.APP_KEY)
        return bool(key) and hmac.compare_digest(key.encode(), expected.encode())

    def auth_redirect(self, origin, key):
        params = urlencode({
            "client_id": str(self.env.STRAVA_CLIENT_ID),
            "redirect_uri": f"{origin}/callback",
            "response_type": "code",
            "approval_prompt": "auto",
            "scope": "read,activity:read_all",
            "state": key,
        })
        return Response("", status=302, headers={"Location": f"{STRAVA}/oauth/authorize?{params}"})

    async def callback(self, origin, q):
        if not self._authorized(q.get("state")):
            return _html("Invalid state", 403)
        if q.get("error"):
            return _html(f"Strava authorization failed: {q['error']}", 400)
        scope = q.get("scope", "")
        if "activity:read" not in scope:
            return _html("Please allow access to your activities and try again.", 400)
        try:
            tok = await self._token_request({"grant_type": "authorization_code", "code": q.get("code", "")})
        except StravaError as e:
            return _html(f"Token exchange failed: {e}", 502)
        await self.env.KV.delete(CACHE_KEY)
        name = (tok.get("athlete") or {}).get("firstname", "athlete")
        return _html(f"Connected, {name}! Your LaMetric will show your Strava stats on its next poll.")

    async def _token_request(self, extra):
        body = urlencode({
            "client_id": str(self.env.STRAVA_CLIENT_ID),
            "client_secret": str(self.env.STRAVA_CLIENT_SECRET),
            **extra,
        })
        resp = await fetch(
            f"{STRAVA}/oauth/token",
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            body=body,
        )
        text = await resp.text()
        if resp.status != 200:
            raise StravaError(f"HTTP {resp.status}: {text[:200]}")
        data = json.loads(text)
        old = json.loads(_str(await self.env.KV.get(TOKENS_KEY)) or "{}")
        tokens = {
            "access_token": data["access_token"],
            "refresh_token": data["refresh_token"],
            "expires_at": data["expires_at"],
            "athlete_id": (data.get("athlete") or {}).get("id") or old.get("athlete_id"),
        }
        await self.env.KV.put(TOKENS_KEY, json.dumps(tokens))
        return data

    async def _access_token(self):
        raw = _str(await self.env.KV.get(TOKENS_KEY))
        if not raw:
            return None, None
        tokens = json.loads(raw)
        if tokens["expires_at"] - 300 < time.time():
            await self._token_request({"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]})
            tokens = json.loads(_str(await self.env.KV.get(TOKENS_KEY)))
        return tokens["access_token"], tokens["athlete_id"]

    # ---------------------------------------------------------------- data

    async def _get(self, path, token):
        resp = await fetch(f"{STRAVA}/api/v3{path}", headers={"Authorization": f"Bearer {token}"})
        text = await resp.text()
        if resp.status != 200:
            raise StravaError(f"HTTP {resp.status} on {path}: {text[:200]}")
        return json.loads(text)

    async def _load_data(self, force=False):
        try:
            cached = json.loads(_str(await self.env.KV.get(CACHE_KEY)) or "null")
        except ValueError:
            cached = None
        if cached and not force and time.time() - cached["t"] < CACHE_TTL:
            return cached
        try:
            token, athlete_id = await self._access_token()
            if not token:
                return None
            stats = await self._get(f"/athletes/{athlete_id}/stats", token)
            acts = await self._get("/athlete/activities?per_page=30", token)
        except StravaError as e:
            print(f"Strava error: {e}")
            if cached:
                return cached  # serve stale data rather than an error
            raise
        keep = ("sport_type", "type", "distance", "moving_time", "start_date",
                "start_date_local", "utc_offset")
        data = {
            "t": time.time(),
            "stats": {k: v for k, v in stats.items() if k.startswith("ytd_")},
            "activities": [{k: a.get(k) for k in keep} for a in acts],
        }
        await self.env.KV.put(CACHE_KEY, json.dumps(data))
        return data

    async def frames(self, q):
        try:
            data = await self._load_data(force=_flag(q, "refresh", False))
        except StravaError:
            return _json(message_frames("Strava error"))
        if not data:
            return _json(message_frames("Open /auth to connect Strava"))
        sports = [s.strip().lower() for s in q.get("sports", "run,ride").split(",") if s.strip()]
        return _json(build_frames(
            data["stats"],
            data["activities"],
            sports=sports,
            show_last=_flag(q, "last"),
            show_week=_flag(q, "week"),
            show_chart=_flag(q, "chart"),
        ))
