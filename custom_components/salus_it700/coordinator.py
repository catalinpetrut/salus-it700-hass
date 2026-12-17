"""Data coordinator: polls the Salus cloud, keeps a permanent event archive,
and writes exact-time hourly statistics."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import history as h
from .api import SalusApi, SalusAuthError, SalusConnectionError, SalusRateLimitError
from .const import (
    ARCHIVE_KEEP_DAYS,
    ATTRIBUTE_HOURS,
    BACKOFF_MAX,
    CONF_DEVICE_CODE,
    CONF_EFFICIENCY,
    CONF_HISTORY_HOURS,
    CONF_KWH_PER_M3,
    CONF_KWH_PER_MIN,
    CONF_SCAN_MINUTES,
    DEFAULT_EFFICIENCY,
    DEFAULT_HISTORY_HOURS,
    DEFAULT_KWH_PER_M3,
    DEFAULT_KWH_PER_MIN,
    DEFAULT_SCAN_MINUTES,
    DOMAIN,
    FETCH_OVERLAP,
    FULL_FETCH_AFTER,
    STATS_BACKFILL_DAYS,
)

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1


@dataclass
class SalusData:
    """What the entities read."""

    temperature: float | None = None
    setpoint: float | None = None
    heating: bool | None = None
    minutes_today: float = 0.0
    starts_today: int = 0
    last_cycle: float | None = None
    average_cycle: float | None = None
    heat_today_kwh: float = 0.0
    gas_today_kwh: float = 0.0
    gas_today_m3: float = 0.0
    last_event: datetime | None = None
    properties: dict = field(default_factory=dict)  # API-shaped, last ATTRIBUTE_HOURS


class SalusCoordinator(DataUpdateCoordinator[SalusData]):
    """One coordinator per thermostat."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: SalusApi) -> None:
        self._scan = timedelta(minutes=entry.options.get(CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES))
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {entry.title}",
                         update_interval=self._scan)
        self.api = api
        self.device_code: str = entry.data[CONF_DEVICE_CODE]
        self._store: Store[dict] = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}.events")
        self.archive: dict[str, dict[str, dict]] = {}
        self._loaded = False
        self._last_ok: datetime | None = None  # last successful fetch (this run of HA)
        self.last_error: str | None = None

    # ---- options ----
    def _opt(self, key, default):
        return self.config_entry.options.get(key, default)

    @property
    def slug(self) -> str:
        return self.device_code.split("-")[-1].lower()

    # ---- update ----
    async def _async_update_data(self) -> SalusData:
        if not self._loaded:
            self.archive = (await self._store.async_load() or {}).get("archive", {})
            self._loaded = True

        now = dt_util.utcnow()
        start = self.fetch_start(now)
        try:
            data = await self.api.history(self.device_code, start, now)
        except SalusAuthError as err:
            raise ConfigEntryAuthFailed("Salus login failed") from err
        except SalusRateLimitError as err:
            self.update_interval = min((self.update_interval or self._scan) * 2, BACKOFF_MAX)
            self._issue(True)
            self.last_error = "rate limited"
            raise UpdateFailed(f"Salus rate limit, next try in {self.update_interval}") from err
        except SalusConnectionError as err:
            self.last_error = str(err)
            raise UpdateFailed(f"Salus cloud error: {err}") from err

        self._last_ok = now
        self.update_interval = self._scan
        self._issue(False)
        self.last_error = None

        added = h.merge(self.archive, data.get("properties") or {})
        h.prune(self.archive, now - timedelta(days=ARCHIVE_KEEP_DAYS))
        if added or not self.data:
            self._store.async_delay_save(lambda: {"archive": self.archive}, 30)

        result = self._compute(now)
        try:
            self._write_statistics(now)
        except Exception:  # noqa: BLE001 - statistics must never break the sensors
            _LOGGER.exception("Could not write Salus long-term statistics")
        return result

    def fetch_start(self, now: datetime) -> datetime:
        """Start of the window to fetch: incremental normally, full after a gap."""
        full = now - timedelta(hours=self._opt(CONF_HISTORY_HOURS, DEFAULT_HISTORY_HOURS))
        if self._last_ok is None or now - self._last_ok > FULL_FETCH_AFTER:
            return full
        return max(full, self._last_ok - FETCH_OVERLAP)

    def _compute(self, now: datetime) -> SalusData:
        ps = h.pulses(self.archive)
        local_now = dt_util.as_local(now)
        day_start = dt_util.start_of_local_day(local_now)
        day = h.day_stats(ps, day_start, day_start + timedelta(days=1), now)
        heat = day.minutes * self._opt(CONF_KWH_PER_MIN, DEFAULT_KWH_PER_MIN)
        gas = heat / self._opt(CONF_EFFICIENCY, DEFAULT_EFFICIENCY)
        setp = h.latest(self.archive, "heating_setpoint")
        run = h.latest(self.archive, "running_state")
        events = [a for store in self.archive.values() for a in store]
        return SalusData(
            temperature=h.latest_temperature(self.archive),
            setpoint=float(setp) if isinstance(setp, (int, float)) else None,
            heating=None if run is None else h.is_heating(run),
            minutes_today=day.minutes,
            starts_today=day.starts,
            last_cycle=day.last_cycle,
            average_cycle=day.average_cycle,
            heat_today_kwh=round(heat, 2),
            gas_today_kwh=round(gas, 2),
            gas_today_m3=round(gas / self._opt(CONF_KWH_PER_M3, DEFAULT_KWH_PER_M3), 3),
            last_event=h.parse_at(max(events)) if events else None,
            properties=h.properties_view(self.archive, now - timedelta(hours=ATTRIBUTE_HOURS)),
        )

    # ---- long-term statistics with the exact Salus times ----
    def _write_statistics(self, now: datetime) -> None:
        from homeassistant.components.recorder.models import (  # noqa: PLC0415
            StatisticData,
            StatisticMeanType,
            StatisticMetaData,
        )
        from homeassistant.components.recorder.statistics import (  # noqa: PLC0415
            async_add_external_statistics,
        )

        if "recorder" not in self.hass.config.components:
            return
        ps = h.pulses(self.archive)
        if not ps:
            return
        first = h.floor_hour(ps[0].start)
        last = h.floor_hour(now)  # only completed hours
        hours = h.hourly_minutes(ps, first, last, now)
        if not hours:
            return
        kwh_per_min = self._opt(CONF_KWH_PER_MIN, DEFAULT_KWH_PER_MIN)
        eff = self._opt(CONF_EFFICIENCY, DEFAULT_EFFICIENCY)
        cutoff = last - timedelta(days=STATS_BACKFILL_DAYS)

        def series(scale: float):
            total, rows = 0.0, []
            for start, mins in hours:
                total += mins * scale
                if start >= cutoff:
                    rows.append(StatisticData(start=start, state=round(mins * scale, 4), sum=round(total, 4)))
            return rows

        for key, name, unit, unit_class, scale in (
            ("burner_minutes", "Salus burner minutes", "min", None, 1.0),
            ("gas_energy", "Salus gas energy (estimate)", "kWh", "energy", kwh_per_min / eff),
        ):
            meta = StatisticMetaData(
                has_sum=True, mean_type=StatisticMeanType.NONE, name=f"{name} {self.slug}",
                source=DOMAIN, statistic_id=f"{DOMAIN}:{key}_{self.slug}",
                unit_class=unit_class, unit_of_measurement=unit,
            )
            async_add_external_statistics(self.hass, meta, series(scale))

    def _issue(self, active: bool) -> None:
        issue_id = f"rate_limited_{self.config_entry.entry_id}"
        if active:
            ir.async_create_issue(self.hass, DOMAIN, issue_id, is_fixable=False,
                                  severity=ir.IssueSeverity.WARNING, translation_key="rate_limited")
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
