import logging
from datetime import timedelta
import aiohttp
from homeassistant.exceptions import HomeAssistantError, ConfigEntryNotReady
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from .api import Api
from .const import DOMAIN, PLATFORMS, ACTIONS

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry):
    try:
        api = await Api.create(hass)
    except (OSError, ValueError) as exc:
        raise ConfigEntryNotReady("Local token unavailable") from exc

    async def update():
        try:
            return await api.request("GET", "/status")
        except (OSError, ValueError, aiohttp.ClientError, TimeoutError) as exc:
            raise UpdateFailed("Local system bridge unavailable") from exc

    coordinator = DataUpdateCoordinator(hass, _LOGGER, name=DOMAIN, update_method=update,
                                        update_interval=timedelta(seconds=15))
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def action(call):
        # A dashboard click by an authenticated administrator is required.
        if not call.context.user_id:
            raise HomeAssistantError("An authenticated administrator must request this action")
        try:
            result = await api.request("POST", "/action/" + call.service)
            if not result.get("accepted"):
                raise HomeAssistantError("Action not confirmed")
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from exc
        except (OSError, aiohttp.ClientError, TimeoutError) as exc:
            raise HomeAssistantError("Action result unknown. Check the hub before retrying.") from exc

    for name in ACTIONS:
        async_register_admin_service(hass, DOMAIN, name, action)
    return True

async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    for name in ACTIONS:
        hass.services.async_remove(DOMAIN, name)
    hass.data[DOMAIN].pop(entry.entry_id, None)
    return True
