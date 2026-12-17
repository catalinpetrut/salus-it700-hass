"""Boiler heating on/off."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SalusConfigEntry
from .entity import SalusEntity


async def async_setup_entry(hass: HomeAssistant, entry: SalusConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([SalusHeating(entry.runtime_data)])


class SalusHeating(SalusEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "heating")

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.heating
