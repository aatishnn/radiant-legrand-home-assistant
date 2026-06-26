"""Shared base entity for Legrand Radiant."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import LegrandCoordinator


class LegrandEntity(CoordinatorEntity[LegrandCoordinator]):
    """Base entity backed by the coordinator's per-device state."""

    _attr_has_entity_name = True
    _attr_name = None  # device name is the entity name

    def __init__(self, coordinator: LegrandCoordinator, device_id: str) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        module = coordinator.devices.get(device_id, {})
        self._attr_unique_id = device_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=module.get("name"),
            manufacturer="Legrand",
            model=module.get("deviceModel") or module.get("deviceType"),
            sw_version=module.get("firmwareVersion"),
        )

    @property
    def _state(self) -> dict[str, Any]:
        """Current coordinator state for this device."""
        return self.coordinator.data.get(self._device_id, {})

    @property
    def available(self) -> bool:
        """Entity is available only when the device is reachable."""
        return (
            super().available
            and self._state.get("reachable", False)
            and self._state.get("on") is not None
        )
