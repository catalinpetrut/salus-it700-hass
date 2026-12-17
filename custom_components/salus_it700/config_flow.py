"""Config flow: email, password and the thermostat's device code."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .api import SalusApi, SalusAuthError, SalusConnectionError, SalusRateLimitError
from .const import (
    CONF_API_URL,
    CONF_DEVICE_CODE,
    CONF_EFFICIENCY,
    CONF_HISTORY_HOURS,
    CONF_KWH_PER_M3,
    CONF_KWH_PER_MIN,
    CONF_SCAN_MINUTES,
    DEFAULT_API_URL,
    DEFAULT_EFFICIENCY,
    DEFAULT_HISTORY_HOURS,
    DEFAULT_KWH_PER_M3,
    DEFAULT_KWH_PER_MIN,
    DEFAULT_SCAN_MINUTES,
    DOMAIN,
    MIN_SCAN_MINUTES,
)


async def _validate(hass, data: Mapping[str, Any]) -> None:
    api = SalusApi(async_get_clientsession(hass), data.get(CONF_API_URL, DEFAULT_API_URL),
                   data[CONF_EMAIL], data[CONF_PASSWORD])
    await api.login()
    now = dt_util.utcnow()
    await api.history(data[CONF_DEVICE_CODE].strip(), now - timedelta(hours=24), now)


def _errors_for(err: Exception) -> dict[str, str]:
    if isinstance(err, SalusAuthError):
        return {"base": "invalid_auth"}
    if isinstance(err, SalusRateLimitError):
        return {"base": "rate_limited"}
    return {"base": "cannot_connect"}


class SalusConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_DEVICE_CODE] = user_input[CONF_DEVICE_CODE].strip()
            await self.async_set_unique_id(user_input[CONF_DEVICE_CODE])
            self._abort_if_unique_id_configured()
            try:
                await _validate(self.hass, user_input)
            except (SalusAuthError, SalusRateLimitError, SalusConnectionError) as err:
                errors = _errors_for(err)
            else:
                model = user_input[CONF_DEVICE_CODE].split("-")[2] if user_input[CONF_DEVICE_CODE].count("-") >= 2 else "Salus"
                return self.async_create_entry(title=f"Salus {model}", data=user_input)
        schema = vol.Schema({
            vol.Required(CONF_EMAIL): str,
            vol.Required(CONF_PASSWORD): str,
            vol.Required(CONF_DEVICE_CODE): str,
            vol.Optional(CONF_API_URL, default=DEFAULT_API_URL): str,
        })
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input),
                                    errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            data = {**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            try:
                await _validate(self.hass, data)
            except (SalusAuthError, SalusRateLimitError, SalusConnectionError) as err:
                errors = _errors_for(err)
            else:
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(step_id="reauth_confirm",
                                    data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
                                    description_placeholders={"email": entry.data[CONF_EMAIL]}, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return SalusOptionsFlow()


class SalusOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        schema = vol.Schema({
            vol.Required(CONF_SCAN_MINUTES, default=o.get(CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES)):
                vol.All(vol.Coerce(int), vol.Range(min=MIN_SCAN_MINUTES, max=60)),
            vol.Required(CONF_HISTORY_HOURS, default=o.get(CONF_HISTORY_HOURS, DEFAULT_HISTORY_HOURS)):
                vol.All(vol.Coerce(int), vol.Range(min=24, max=168)),
            vol.Required(CONF_KWH_PER_MIN, default=o.get(CONF_KWH_PER_MIN, DEFAULT_KWH_PER_MIN)):
                vol.All(vol.Coerce(float), vol.Range(min=0.01, max=1.0)),
            vol.Required(CONF_EFFICIENCY, default=o.get(CONF_EFFICIENCY, DEFAULT_EFFICIENCY)):
                vol.All(vol.Coerce(float), vol.Range(min=0.5, max=1.1)),
            vol.Required(CONF_KWH_PER_M3, default=o.get(CONF_KWH_PER_M3, DEFAULT_KWH_PER_M3)):
                vol.All(vol.Coerce(float), vol.Range(min=8.0, max=13.0)),
        })
        return self.async_show_form(step_id="init", data_schema=schema)
