"""Unit tests for the pure history helpers, on a real recorded export."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from custom_components.salus_it700 import history as h

TZ = ZoneInfo("Europe/Bucharest")
SAMPLE = json.loads((Path(__file__).parent / "fixtures" / "history_sample.json").read_text())


def _archive():
    a = {}
    h.merge(a, SAMPLE["properties"])
    return a


def test_merge_is_idempotent():
    a = _archive()
    assert h.merge(a, SAMPLE["properties"]) == 0
    assert len(a["running_state"]) == 146


def test_day_stats_monday_14_dec():
    a = _archive()
    ps = h.pulses(a)
    start = datetime(2026, 12, 14, tzinfo=TZ)
    now = datetime(2026, 12, 15, 9, 0, tzinfo=TZ)
    d = h.day_stats(ps, start, start + timedelta(days=1), now)
    assert round(d.minutes) == 120          # matches the manual analysis of 14 Dec
    assert d.starts == 16          # 1 night pulse at 01:13, 5 in the burst, 10 lone pulses


def test_latest_values():
    a = _archive()
    assert h.latest(a, "heating_setpoint") == 22
    assert h.latest_temperature(a) == 22.1
    assert h.is_heating(h.latest(a, "running_state")) is False


def test_glitch_temperature_is_skipped():
    a = {"current_temperature": {}}
    h.merge(a, {"current_temperature": {"records": [
        {"at": "2026-12-02T18:00:00.000Z", "old_value": 23.1, "value": 23.1},
        {"at": "2026-12-02T18:47:46.000Z", "old_value": 23.1, "value": 80}]}})
    assert h.latest_temperature(a) == 23.1


def test_hourly_minutes_sum_matches_pulses():
    a = _archive()
    ps = h.pulses(a)
    now = datetime(2026, 12, 15, 8, 0, tzinfo=timezone.utc)
    hours = h.hourly_minutes(ps, h.floor_hour(ps[0].start), h.floor_hour(now), now)
    total = sum(m for _, m in hours)
    expected = sum(p.minutes(now) for p in ps if p.end and p.end <= now)
    assert abs(total - expected) < 0.5


def test_prune_keeps_newest():
    a = _archive()
    h.prune(a, datetime(2030, 1, 1, tzinfo=timezone.utc))
    assert all(len(v) == 1 for v in a.values())


def test_properties_view_window():
    a = _archive()
    since = datetime(2026, 12, 14, tzinfo=timezone.utc)
    view = h.properties_view(a, since)
    assert all(h.parse_at(r["at"]) >= since for r in view["running_state"]["records"])
