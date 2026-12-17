"""Salus IT700 (Open API) integration."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SalusApi
from .const import CONF_API_URL, DEFAULT_API_URL
from .coordinator import SalusCoordinator

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]

type SalusConfigEntry = ConfigEntry[SalusCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: SalusConfigEntry) -> bool:
    api = SalusApi(async_get_clientsession(hass), entry.data.get(CONF_API_URL, DEFAULT_API_URL),
                   entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD])
    coordinator = SalusCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_options))
    return True


async def _reload_on_options(hass: HomeAssistant, entry: SalusConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SalusConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
