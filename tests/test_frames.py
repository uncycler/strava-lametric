from datetime import datetime, timezone

from frames import build_frames, fmt_effort, fmt_km, message_frames

# Wednesday 2026-12-09 18:00 UTC == 19:00 in Zurich (utc_offset 3600)
NOW = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)

STATS = {
    "ytd_run_totals": {"distance": 1234567.0, "count": 150},
    "ytd_ride_totals": {"distance": 4321000.0, "count": 80},
    "ytd_swim_totals": {"distance": 25000.0, "count": 12},
}


def act(sport, local, dist, secs, offset=3600):
    return {
        "sport_type": sport,
        "distance": dist,
        "moving_time": secs,
        "start_date": local + "Z",  # good enough for sorting in tests
        "start_date_local": local + "Z",
        "utc_offset": offset,
    }


ACTS = [
    act("Run", "2026-12-09T07:00:00", 10200, 3182),      # today, 5:12/km
    act("Ride", "2026-12-07T12:00:00", 40000, 4800),     # Monday, 30 km/h
    act("Run", "2026-12-06T09:00:00", 21100, 6300),      # last Sunday -> not this week
]


def test_formatters():
    assert fmt_km(1234567) == "1235km"
    assert fmt_km(10200) == "10.2km"
    assert fmt_effort(ACTS[0]) == "5:11/km"
    assert fmt_effort(ACTS[1]) == "30.0km/h"


def test_build_frames_full():
    out = build_frames(STATS, ACTS, now_utc=NOW)["frames"]
    assert [f["index"] for f in out] == list(range(len(out)))
    assert out[0] == {"index": 0, "icon": "i1253", "text": "1235km"}
    assert out[1] == {"index": 1, "icon": "i1139", "text": "4321km"}
    assert out[2]["text"] == "Today 10.2km 5:11/km"
    assert out[3]["text"] == "50.2km 2x"
    assert out[4]["chartData"] == [40, 0, 10, 0, 0, 0, 0]


def test_options():
    out = build_frames(STATS, ACTS, now_utc=NOW, sports=["swim"],
                       show_last=False, show_week=False)["frames"]
    assert out == [{"index": 0, "icon": "i1240", "text": "25.0km"}]


def test_no_activities():
    out = build_frames(STATS, [], now_utc=NOW, sports=[], show_chart=False)["frames"]
    assert out[0]["text"] == "0.0km 0x"


def test_message():
    assert message_frames("x")["frames"][0]["text"] == "x"
