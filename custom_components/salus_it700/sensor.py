"""Sensors for the Salus thermostat."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfTemperature, UnitOfTime, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SalusConfigEntry
from .coordinator import SalusData
from .entity import SalusEntity


@dataclass(frozen=True, kw_only=True)
class SalusSensorDescription(SensorEntityDescription):
    value: Callable[[SalusData], Any]


SENSORS: tuple[SalusSensorDescription, ...] = (
    SalusSensorDescription(
        key="temperature", device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1, value=lambda d: d.temperature),
    SalusSensorDescription(
        key="heating_setpoint", device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1, value=lambda d: d.setpoint),
    SalusSensorDescription(
        key="heating_minutes_today", device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING, native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=1, value=lambda d: d.minutes_today),
    SalusSensorDescription(
        key="heating_starts_today", state_class=SensorStateClass.TOTAL_INCREASING,
        value=lambda d: d.starts_today),
    SalusSensorDescription(
        key="last_cycle", device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES, suggested_display_precision=1,
        value=lambda d: d.last_cycle),
    SalusSensorDescription(
        key="average_cycle_today", device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES, suggested_display_precision=1,
        value=lambda d: d.average_cycle),
    SalusSensorDescription(
        key="heat_today", device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1, value=lambda d: d.heat_today_kwh),
    SalusSensorDescription(
        key="gas_today", device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1, value=lambda d: d.gas_today_kwh),
    SalusSensorDescription(
        key="gas_volume_today", device_class=SensorDeviceClass.GAS,
        state_class=SensorStateClass.TOTAL_INCREASING, native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        suggested_display_precision=2, value=lambda d: d.gas_today_m3),
)


async def async_setup_entry(hass: HomeAssistant, entry: SalusConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [SalusSensor(coordinator, d) for d in SENSORS]
    entities.append(SalusHistorySensor(coordinator))
    async_add_entities(entities)


class SalusSensor(SalusEntity, SensorEntity):
    entity_description: SalusSensorDescription

    def __init__(self, coordinator, description: SalusSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.entity_description.value(self.coordinator.data)


class SalusHistorySensor(SalusEntity, SensorEntity):
    """Exact Salus history (last 4 days) as an attribute, for dashboards.

    State = time of the newest Salus event. The big 'properties' attribute is
    not written to the database.
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"properties"})

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "history")

    @property
    def native_value(self):
        return self.coordinator.data.last_event

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"properties": self.coordinator.data.properties}
