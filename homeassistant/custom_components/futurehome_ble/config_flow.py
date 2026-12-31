"""Configure the local Futurehome BLE scanner."""
import re

import voluptuous as vol
from homeassistant import config_entries

DOMAIN = "futurehome_ble"
MAC = re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")


class FuturehomeBLEConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            source = str(user_input["source"]).strip().upper()
            if MAC.fullmatch(source):
                await self.async_set_unique_id(source)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Futurehome BLE", data={"source": source})
            errors["source"] = "invalid_mac"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required("source"): str}),
            errors=errors,
        )
