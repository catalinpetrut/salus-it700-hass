"""Config flow and setup against a mocked Salus API."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.salus_it700.const import CONF_DEVICE_CODE, DEFAULT_API_URL, DOMAIN

DEVICE = "SAWZ600GW-0011223344AA-IT700TX-0011223344556677"
SAMPLE = json.loads((Path(__file__).parent / "fixtures" / "history_sample.json").read_text())
DATA = {CONF_EMAIL: "me@example.com", CONF_PASSWORD: "secret", CONF_DEVICE_CODE: DEVICE}


def _mock_api(aioclient_mock, login_status=200):
    aioclient_mock.post(f"{DEFAULT_API_URL}/login", status=login_status,
                        json={"data": {"access_token": "T" * 40}} if login_status == 200 else {})
    aioclient_mock.get(f"{DEFAULT_API_URL}/premium-lite/history/{DEVICE}", json=SAMPLE)


async def test_config_flow_success(enable_custom_integrations, hass: HomeAssistant, aioclient_mock) -> None:
    _mock_api(aioclient_mock)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.salus_it700.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], DATA)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Salus IT700TX"
    assert result["data"][CONF_DEVICE_CODE] == DEVICE


async def test_config_flow_bad_login(enable_custom_integrations, hass: HomeAssistant, aioclient_mock) -> None:
    _mock_api(aioclient_mock, login_status=401)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], DATA)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


@pytest.mark.freeze_time("2026-12-15T08:00:00+00:00")
async def test_setup_creates_entities(enable_custom_integrations, hass: HomeAssistant, aioclient_mock, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Bucharest")
    _mock_api(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id=DEVICE, title="Salus IT700TX")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    states = {s.entity_id: s for s in hass.states.async_all()}
    print(sorted(states))
    temp = states["sensor.salus_it700tx_temperature"]
    assert float(temp.state) == 22.1
    assert float(states["sensor.salus_it700tx_heating_setpoint"].state) == 22
    assert states["binary_sensor.salus_it700tx_heating"].state == "off"
    # 15 Dec local day up to 10:00 local: the 04:30-06:00 burst plus lone pulses
    assert float(states["sensor.salus_it700tx_heating_today"].state) > 60
    hist = states["sensor.salus_it700tx_history"]
    assert len(hist.attributes["properties"]["running_state"]["records"]) > 100


@pytest.mark.freeze_time("2026-12-15T08:00:00+00:00")
async def test_statistics_written(recorder_mock, enable_custom_integrations, hass: HomeAssistant, aioclient_mock) -> None:
    from homeassistant.components.recorder.statistics import statistics_during_period
    from homeassistant.components.recorder.util import get_instance
    from homeassistant.util import dt as dt_util

    await hass.config.async_set_time_zone("Europe/Bucharest")
    _mock_api(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id=DEVICE, title="Salus IT700TX")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await get_instance(hass).async_block_till_done()

    sid = f"{DOMAIN}:burner_minutes_0011223344556677"
    start = dt_util.parse_datetime("2026-12-13T22:00:00+00:00")
    end = dt_util.parse_datetime("2026-12-14T22:00:00+00:00")
    stats = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, end, {sid}, "hour", None, {"state", "sum"})
    rows = stats[sid]
    assert abs(sum(r["state"] for r in rows) - 120) < 1     # 14 Dec local day = 120 burner minutes


@pytest.mark.freeze_time("2026-12-15T08:00:00+00:00")
async def test_incremental_fetch(enable_custom_integrations, hass: HomeAssistant, aioclient_mock, freezer: FrozenDateTimeFactory) -> None:
    """First fetch takes 96 h; the next ones only since the last fetch minus 1 h;
    after a gap of over 1 h it takes 96 h again."""
    from datetime import timedelta
    from custom_components.salus_it700.coordinator import SalusCoordinator  # noqa: F401

    await hass.config.async_set_time_zone("Europe/Bucharest")
    _mock_api(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id=DEVICE, title="Salus IT700TX")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coord = entry.runtime_data

    def starts():
        return [str(c[1].query["start_date"]) for c in aioclient_mock.mock_calls if "history" in str(c[1])]

    assert starts()[-1] == "2026-12-11T08:00:00Z"          # first run: 96 h

    freezer.tick(timedelta(minutes=5))
    await coord.async_refresh()
    assert starts()[-1] == "2026-12-15T07:00:00Z"          # last ok 08:00 minus 1 h

    freezer.tick(timedelta(minutes=5))
    await coord.async_refresh()
    assert starts()[-1] == "2026-12-15T07:05:00Z"

    freezer.tick(timedelta(hours=3))                         # HA was busy / offline
    await coord.async_refresh()
    assert starts()[-1] == "2026-12-11T11:10:00Z"          # full 96 h again
