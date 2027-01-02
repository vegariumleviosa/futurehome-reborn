from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

HUB = DeviceInfo(identifiers={(DOMAIN, "hub")}, name="Futurehome Zigbee",
                 manufacturer="Futurehome Reborn", model="Local Zigbee bridge")


class HubEntity(CoordinatorEntity):
    _attr_has_entity_name = True
    _attr_device_info = HUB
