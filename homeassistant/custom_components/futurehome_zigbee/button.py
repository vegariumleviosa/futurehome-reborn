import aiohttp
from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from .entity import HubEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([PairButton(entry.runtime_data, "start"),
                        PairButton(entry.runtime_data, "stop")])


class PairButton(HubEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, action):
        super().__init__(coordinator)
        self.action = action
        self._attr_unique_id = f"futurehome_zigbee_pair_{action}"
        self._attr_name = "Start pairing (60 seconds)" if action == "start" else "Stop pairing"
        self._attr_icon = "mdi:plus-network" if action == "start" else "mdi:close-network"

    @property
    def available(self):
        if not super().available:
            return False
        idle = self.coordinator.data.get("pairing") == "idle"
        return idle if self.action == "start" else not idle

    async def async_press(self):
        try:
            await self.coordinator.api.pair(self.action)
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise HomeAssistantError("Pairing request failed or network is already busy") from exc
        await self.coordinator.async_request_refresh()
