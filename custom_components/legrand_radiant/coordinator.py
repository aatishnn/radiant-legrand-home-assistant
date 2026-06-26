"""Data update coordinator for Legrand Radiant."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CannotConnect, DeviceUnavailable, InvalidAuth, LegrandCloudApi
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class LegrandCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Polls the Legrand cloud for device state.

    Discovery runs once (devices are static); each cycle reads authoritative
    live state per device via getState. A device that is offline (API 404) is
    marked unreachable rather than failing the whole update.
    """

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, api: LegrandCloudApi
    ) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=interval),
        )
        self.api = api
        # Static per-device metadata from discovery: id -> module dict.
        self.devices: dict[str, dict[str, Any]] = {}

    async def _async_discover(self) -> None:
        """Discover devices once and cache their metadata."""
        try:
            modules = await self.api.async_discover()
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed(f"Authentication failed: {err}") from err
        except CannotConnect as err:
            raise UpdateFailed(f"Cannot connect: {err}") from err
        self.devices = {m["id"]: m for m in modules if m.get("id")}
        _LOGGER.debug("Discovered %d Legrand device(s)", len(self.devices))

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        if not self.devices:
            await self._async_discover()

        data: dict[str, dict[str, Any]] = {}
        for device_id, module in self.devices.items():
            entry: dict[str, Any] = {
                "name": module.get("name"),
                "device_type": module.get("deviceType"),
                "plant_id": module.get("plantId"),
                "reachable": True,
            }
            try:
                state = await self.api.async_get_state(device_id)
            except DeviceUnavailable:
                entry["reachable"] = False
                state = None
            except InvalidAuth as err:
                # Token/auth problem affects every device; trigger reauth.
                raise ConfigEntryAuthFailed(f"Authentication failed: {err}") from err
            except CannotConnect as err:
                entry["reachable"] = False
                _LOGGER.debug("getState failed for %s: %s", device_id, err)
                state = None

            if state is not None:
                entry["on"] = state["on"]
                entry["brightness"] = state.get("brightness")
            else:
                entry["on"] = None
                entry["brightness"] = None

            data[device_id] = entry

        return data
