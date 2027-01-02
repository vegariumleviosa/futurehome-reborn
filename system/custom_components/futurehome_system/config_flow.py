import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from .api import Api
from .const import DOMAIN

class FuturehomeSystemConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id("local-futurehome-system")
        self._abort_if_unique_id_configured()
        errors = {}
        if user_input is not None:
            try:
                api = await Api.create(self.hass)
                await api.request("GET", "/status")
            except (OSError, ValueError, aiohttp.ClientError, TimeoutError):
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title="Futurehome Reborn", data={})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}), errors=errors)
