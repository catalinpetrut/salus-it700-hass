"""Pure helpers for Salus history records (no Home Assistant imports, unit-tested).

A record from the Salus Open API looks like
    {"at": "2026-12-14T06:00:51.000Z", "old_value": ..., "value": ...}
For running_state the values are {"heating": bool, "cooling": bool}.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


def parse_at(at: str) -> datetime:
    """Parse the API's ISO time (UTC, with Z)."""
    return datetime.fromisoformat(at.replace("Z", "+00:00"))


def is_heating(value) -> bool:
    if isinstance(value, dict):
        return bool(value.get("heating"))
    return "heat" in str(value).lower()


def merge(archive: dict[str, dict[str, dict]], properties: dict) -> int:
    """Merge API 'properties' into the archive {prop: {at: record}}. Returns new records."""
    added = 0
    for prop, block in (properties or {}).items():
        if not isinstance(block, dict):
            continue
        store = archive.setdefault(prop, {})
        for rec in block.get("records", []) or []:
            at = rec.get("at") if isinstance(rec, dict) else None
            if not at:
                continue
            if at not in store:
                added += 1
            store[at] = {"at": at, "old_value": rec.get("old_value"), "value": rec.get("value")}
    return added


def prune(archive: dict[str, dict[str, dict]], keep_after: datetime) -> None:
    """Drop records older than keep_after, but always keep the newest one per property."""
    for prop, store in archive.items():
        if not store:
            continue
        newest = max(store)
        for at in [a for a in store if a != newest and parse_at(a) < keep_after]:
            del store[at]


def sorted_records(archive: dict, prop: str) -> list[dict]:
    store = archive.get(prop) or {}
    return [store[k] for k in sorted(store)]


def latest(archive: dict, prop: str):
    recs = sorted_records(archive, prop)
    return recs[-1]["value"] if recs else None


def latest_temperature(archive: dict) -> float | None:
    """Newest plausible temperature (skips glitches such as the 80 °C reading)."""
    for rec in reversed(sorted_records(archive, "current_temperature")):
        try:
            val = float(rec["value"])
        except (TypeError, ValueError):
            continue
        if 5 < val < 35:
            return val
    return None


def properties_view(archive: dict, since: datetime) -> dict:
    """API-shaped 'properties' for records at or after 'since' (for dashboards)."""
    out = {}
    for prop in archive:
        recs = [r for r in sorted_records(archive, prop) if parse_at(r["at"]) >= since]
        out[prop] = {"count": len(recs), "records": recs}
    return out


@dataclass(frozen=True)
class Pulse:
    start: datetime
    end: datetime | None  # None = still burning

    def minutes(self, now: datetime) -> float:
        return ((self.end or now) - self.start).total_seconds() / 60


def pulses(archive: dict) -> list[Pulse]:
    """Burner pulses from running_state transitions."""
    out: list[Pulse] = []
    start: datetime | None = None
    recs = sorted_records(archive, "running_state")
    if recs and is_heating(recs[0].get("old_value")):
        start = None  # started before our first record: unknown start, skip it
    for rec in recs:
        t = parse_at(rec["at"])
        on = is_heating(rec["value"])
        if on and start is None:
            start = t
        elif not on and start is not None:
            out.append(Pulse(start, t))
            start = None
    if start is not None:
        out.append(Pulse(start, None))
    return out


def overlap_minutes(p: Pulse, a: datetime, b: datetime, now: datetime) -> float:
    s, e = max(p.start, a), min(p.end or now, b)
    return max(0.0, (e - s).total_seconds() / 60)


@dataclass(frozen=True)
class DayStats:
    minutes: float
    starts: int
    last_cycle: float | None
    average_cycle: float | None


def day_stats(ps: Iterable[Pulse], day_start: datetime, day_end: datetime, now: datetime) -> DayStats:
    ps = list(ps)
    mins = sum(overlap_minutes(p, day_start, day_end, now) for p in ps)
    started = [p for p in ps if day_start <= p.start < day_end]
    done = [p for p in ps if p.end is not None]
    last = done[-1].minutes(now) if done else None
    avg = (sum(p.minutes(now) for p in started) / len(started)) if started else None
    return DayStats(round(mins, 1), len(started), None if last is None else round(last, 1),
                    None if avg is None else round(avg, 1))


def hourly_minutes(ps: Iterable[Pulse], first_hour: datetime, last_hour: datetime, now: datetime) -> list[tuple[datetime, float]]:
    """Burner minutes per whole UTC hour from first_hour up to (not incl.) last_hour."""
    ps = list(ps)
    out = []
    h = first_hour
    while h < last_hour:
        nxt = h + timedelta(hours=1)
        out.append((h, round(sum(overlap_minutes(p, h, nxt, now) for p in ps), 2)))
        h = nxt
    return out


def floor_hour(t: datetime) -> datetime:
    return t.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
