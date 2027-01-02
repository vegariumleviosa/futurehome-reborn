from datetime import timedelta
import logging

import aiohttp
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Api
from .const import DOMAIN, PLATFORMS

_LOGGER = logging.getLogger(__name__)


class Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, api):
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(seconds=5))
        self.api = api

    async def _async_update_data(self):
        try:
            return await self.api.status()
        except (OSError, ValueError, aiohttp.ClientError, TimeoutError) as exc:
            raise UpdateFailed("Local Futurehome Zigbee bridge unavailable") from exc


async def async_setup_entry(hass, entry):
    try:
        api = await Api.create(hass)
    except (OSError, ValueError) as exc:
        raise ConfigEntryNotReady("Management token not available") from exc
    coordinator = Coordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
