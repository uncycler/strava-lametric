"""Pure logic: turn Strava API data into LaMetric frames.

No Worker / network imports here so it can be unit-tested with plain CPython.
"""

from datetime import datetime, timedelta, timezone

ICON_STRAVA = 1240
ICON_RUN = 1253
ICON_RIDE = 1139
ICON_CALENDAR = 66

SPORTS = {
    "run": {
        "types": {"Run", "TrailRun", "VirtualRun"},
        "ytd": "ytd_run_totals",
        "icon": ICON_RUN,
    },
    "ride": {
        "types": {
            "Ride", "VirtualRide", "GravelRide", "MountainBikeRide",
            "EBikeRide", "EMountainBikeRide", "Velomobile", "Handcycle",
        },
        "ytd": "ytd_ride_totals",
        "icon": ICON_RIDE,
    },
    "swim": {
        "types": {"Swim"},
        "ytd": "ytd_swim_totals",
        "icon": ICON_STRAVA,  # no swim icon in the public gallery
    },
}


def sport_of(activity):
    t = activity.get("sport_type") or activity.get("type")
    for name, cfg in SPORTS.items():
        if t in cfg["types"]:
            return name
    return None


def icon(n):
    return f"i{n}"


def fmt_km(meters):
    km = (meters or 0) / 1000
    if km >= 100:
        return f"{km:.0f}km"
    return f"{km:.1f}km"


def fmt_duration(seconds):
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h{m:02d}"
    return f"{m}:{s:02d}"


def fmt_effort(activity):
    """Pace for runs (min/km), speed for rides (km/h), pace/100m for swims."""
    dist = activity.get("distance") or 0
    secs = activity.get("moving_time") or 0
    if not dist or not secs:
        return None
    sport = sport_of(activity)
    if sport == "run":
        p = secs / (dist / 1000)
        return f"{int(p // 60)}:{int(p % 60):02d}/km"
    if sport == "ride":
        return f"{dist / secs * 3.6:.1f}km/h"
    if sport == "swim":
        p = secs / (dist / 100)
        return f"{int(p // 60)}:{int(p % 60):02d}/100m"
    return None


def local_dt(activity):
    # start_date_local is wall-clock time with a misleading "Z" suffix.
    return datetime.strptime(activity["start_date_local"][:19], "%Y-%m-%dT%H:%M:%S")


def local_now(activities, now_utc):
    """Athlete-local 'now', using the utc_offset of their latest activity."""
    offset = activities[0].get("utc_offset", 0) if activities else 0
    return (now_utc + timedelta(seconds=offset)).replace(tzinfo=None)


def day_label(dt, now):
    delta = (now.date() - dt.date()).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Yday"
    if delta < 7:
        return dt.strftime("%a")
    return dt.strftime("%d.%m")


def ytd_frames(stats, sports):
    frames = []
    for name in sports:
        cfg = SPORTS.get(name)
        if not cfg:
            continue
        totals = stats.get(cfg["ytd"]) or {}
        frames.append({"icon": icon(cfg["icon"]), "text": fmt_km(totals.get("distance"))})
    return frames


def last_activity_frame(activities, now):
    if not activities:
        return None
    a = activities[0]
    sport = sport_of(a)
    parts = [day_label(local_dt(a), now)]
    if a.get("distance"):
        parts.append(fmt_km(a["distance"]))
    effort = fmt_effort(a)
    parts.append(effort or fmt_duration(a.get("moving_time")))
    ic = SPORTS[sport]["icon"] if sport else ICON_STRAVA
    return {"icon": icon(ic), "text": " ".join(parts)}


def week_frames(activities, now, chart=True):
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    daily = [0.0] * 7
    count = 0
    for a in activities:
        dt = local_dt(a)
        if dt < monday:
            continue
        count += 1
        daily[dt.weekday()] += (a.get("distance") or 0) / 1000
    total_m = sum(daily) * 1000
    frames = [{"icon": icon(ICON_CALENDAR), "text": f"{fmt_km(total_m)} {count}x"}]
    if chart:
        # LaMetric chart frame: one bar per day (Mon..Sun), integers only.
        frames.append({"chartData": [round(d) for d in daily]})
    return frames


def build_frames(stats, activities, now_utc=None, sports=("run", "ride"),
                 show_last=True, show_week=True, show_chart=True):
    now_utc = now_utc or datetime.now(timezone.utc)
    activities = sorted(activities or [], key=lambda a: a["start_date"], reverse=True)
    now = local_now(activities, now_utc)

    frames = ytd_frames(stats or {}, sports)
    if show_last:
        f = last_activity_frame(activities, now)
        if f:
            frames.append(f)
    if show_week:
        frames.extend(week_frames(activities, now, chart=show_chart))
    if not frames:
        frames = [{"icon": icon(ICON_STRAVA), "text": "No data"}]
    return {"frames": [dict(f, index=i) for i, f in enumerate(frames)]}


def message_frames(text):
    return {"frames": [{"index": 0, "icon": icon(ICON_STRAVA), "text": text}]}
