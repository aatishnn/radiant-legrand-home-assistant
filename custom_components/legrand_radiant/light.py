"""Light platform for Legrand Radiant (wifiDimmer devices)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import LegrandConfigEntry
from .const import DEVICE_TYPE_DIMMER
from .entity import LegrandEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LegrandConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Legrand dimmers as lights."""
    coordinator = entry.runtime_data
    async_add_entities(
        LegrandLight(coordinator, device_id)
        for device_id, module in coordinator.devices.items()
        if module.get("deviceType") == DEVICE_TYPE_DIMMER
    )


def _level_to_ha(level: int | None) -> int | None:
    """Legrand level (0-100) -> HA brightness (0-255)."""
    if level is None:
        return None
    return round(level * 255 / 100)


def _ha_to_level(brightness: int) -> int:
    """HA brightness (0-255) -> Legrand level (1-100)."""
    return max(1, round(brightness * 100 / 255))


class LegrandLight(LegrandEntity, LightEntity):
    """A Legrand Radiant WiFi dimmer."""

    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    @property
    def is_on(self) -> bool | None:
        return self._state.get("on")

    @property
    def brightness(self) -> int | None:
        return _level_to_ha(self._state.get("brightness"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        if ATTR_BRIGHTNESS in kwargs:
            level = _ha_to_level(kwargs[ATTR_BRIGHTNESS])
            await self.coordinator.api.async_set_brightness(self._device_id, level)
        else:
            await self.coordinator.api.async_set_state(self._device_id, True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.api.async_set_state(self._device_id, False)
        await self.coordinator.async_request_refresh()
