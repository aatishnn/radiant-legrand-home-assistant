"""The Legrand Radiant integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import LegrandAuth, LegrandCloudApi
from .const import CONF_EMAIL, CONF_PASSWORD, CONF_REFRESH_TOKEN, DOMAIN
from .coordinator import LegrandCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SWITCH]

LegrandConfigEntry = ConfigEntry[LegrandCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: LegrandConfigEntry) -> bool:
    """Set up Legrand Radiant from a config entry."""
    auth = LegrandAuth(
        entry.data[CONF_EMAIL],
        entry.data[CONF_PASSWORD],
        refresh_token=entry.data.get(CONF_REFRESH_TOKEN),
    )
    session = async_get_clientsession(hass)
    api = LegrandCloudApi(auth, session)

    coordinator = LegrandCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()

    # Persist a rotated refresh token so restarts skip the full B2C login.
    new_refresh = auth.refresh_token
    if new_refresh and new_refresh != entry.data.get(CONF_REFRESH_TOKEN):
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_REFRESH_TOKEN: new_refresh}
        )

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_options))
    return True


async def _async_reload_on_options(
    hass: HomeAssistant, entry: LegrandConfigEntry
) -> None:
    """Reload the entry when its options (e.g. scan interval) change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: LegrandConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
