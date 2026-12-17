"""Base entity: one device per thermostat."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SalusCoordinator


class SalusEntity(CoordinatorEntity[SalusCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: SalusCoordinator, key: str) -> None:
        super().__init__(coordinator)
        code = coordinator.device_code
        parts = code.split("-")
        self._attr_unique_id = f"{code}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, code)},
            manufacturer="Salus",
            model=parts[2] if len(parts) >= 3 else None,
            name=f"Salus {parts[2]}" if len(parts) >= 3 else "Salus thermostat",
            serial_number=parts[-1] if parts else None,
        )
