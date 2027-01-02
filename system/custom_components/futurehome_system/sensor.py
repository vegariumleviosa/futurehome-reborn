from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

SENSORS = {
    "cpu_temperature": ("CPU temperature", "°C", "mdi:thermometer"),
    "cpu_usage": ("CPU usage", "%", "mdi:cpu-64-bit"),
    "memory_usage": ("Memory usage", "%", "mdi:memory"),
    "root_usage": ("Root usage", "%", "mdi:harddisk"),
    "root_free": ("Root free", "GiB", "mdi:harddisk"),
    "usb_usage": ("USB usage", "%", "mdi:usb-flash-drive"),
    "usb_free": ("USB free", "GiB", "mdi:usb-flash-drive"),
    "usb": ("USB", None, "mdi:usb"),
    "wifi_signal": ("WiFi signal", "dBm", "mdi:wifi"),
    "uptime": ("Uptime", "h", "mdi:clock-outline"),
    "zigbee": ("Zigbee", None, "mdi:zigbee"),
    "ble": ("BLE", None, "mdi:bluetooth"),
    "camera": ("Camera", None, "mdi:cctv"),
    "home_assistant": ("Home Assistant", None, "mdi:home-assistant"),
    "zwave": ("Z-Wave", None, "mdi:z-wave"),
    "backup": ("Backup", None, "mdi:backup-restore"),
    "backup_timer": ("Backup timer", None, "mdi:timer-outline"),
    "backup_result": ("Backup result", None, "mdi:check-circle-outline"),
    "backup_last_run": ("Backup last run", None, "mdi:history"),
    "backup_next_run": ("Backup next run", None, "mdi:calendar-clock"),
}

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SystemSensor(coordinator, key, *details) for key, details in SENSORS.items()])

class SystemSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _attr_device_info = {"identifiers": {(DOMAIN, "local-system")}, "name": "Futurehome Reborn",
                         "manufacturer": "Futurehome Reborn", "model": "Cube 2v0 system",
                         "sw_version": "0.1.0"}

    def __init__(self, coordinator, key, name, unit, icon):
        super().__init__(coordinator)
        self.key = key
        self._attr_name = name
        self._attr_unique_id = "futurehome_reborn_" + key
        self._attr_suggested_object_id = "futurehome_reborn_" + key
        self._attr_native_unit_of_measurement = unit
        self._attr_icon = icon

    @property
    def native_value(self):
        return self.coordinator.data.get(self.key)
