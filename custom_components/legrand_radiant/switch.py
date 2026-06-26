"""Switch platform for Legrand Radiant (wifiSwitch devices)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import LegrandConfigEntry
from .const import DEVICE_TYPE_SWITCH
from .entity import LegrandEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LegrandConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Legrand switches."""
    coordinator = entry.runtime_data
    async_add_entities(
        LegrandSwitch(coordinator, device_id)
        for device_id, module in coordinator.devices.items()
        if module.get("deviceType") == DEVICE_TYPE_SWITCH
    )


class LegrandSwitch(LegrandEntity, SwitchEntity):
    """A Legrand Radiant WiFi switch."""

    @property
    def is_on(self) -> bool | None:
        return self._state.get("on")

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.api.async_set_state(self._device_id, True)
        self._set_optimistic(on=True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.api.async_set_state(self._device_id, False)
        self._set_optimistic(on=False)
        await self.coordinator.async_request_refresh()
