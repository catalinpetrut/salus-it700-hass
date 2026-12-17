"""Diagnostics download (credentials removed)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from . import SalusConfigEntry

TO_REDACT = {CONF_EMAIL, CONF_PASSWORD}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: SalusConfigEntry) -> dict[str, Any]:
    c = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "update_interval": str(c.update_interval),
        "last_error": c.last_error,
        "api_requests_since_start": c.api.requests,
        "archive_records": {k: len(v) for k, v in c.archive.items()},
        "today": {k: v for k, v in vars(c.data).items() if k != "properties"} if c.data else None,
    }
