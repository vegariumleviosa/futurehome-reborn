from datetime import datetime

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    EntityCategory, PERCENTAGE, UnitOfTemperature, UnitOfPressure, UnitOfElectricPotential,
)
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .entity import HubEntity
from .lock import DANALOCK_DEVICE

# Names, device class and unit are independent of the legacy REST entity names.
METRICS = {
    "temperature": ("Temperature", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS),
    "humidity": ("Humidity", SensorDeviceClass.HUMIDITY, PERCENTAGE),
    "pressure": ("Pressure", SensorDeviceClass.ATMOSPHERIC_PRESSURE, UnitOfPressure.HPA),
    "battery_voltage": ("Battery voltage", SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT),
    "last_seen": ("Last seen", SensorDeviceClass.TIMESTAMP, None),
}


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    known = set()
    async_add_entities([PairState(coordinator)])
    if coordinator.data.get("danalock") is not None:
        async_add_entities([DanalockSensor(coordinator, "battery"), DanalockSensor(coordinator, "last_seen")])

    @callback
    def discover():
        created = []
        for key, data in coordinator.data.get("devices", {}).items():
            if key in known or data.get("model") != "lumi.weather":
                continue
            known.add(key)
            created.extend(WeatherSensor(coordinator, key, data, metric) for metric in METRICS)
        if created:
            async_add_entities(created)

    entry.async_on_unload(coordinator.async_add_listener(discover))
    discover()


class PairState(HubEntity, SensorEntity):
    _attr_unique_id = "futurehome_zigbee_pairing_status"
    _attr_name = "Pairing status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:zigbee"

    @property
    def native_value(self):
        return self.coordinator.data.get("pairing")

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        return {"seconds_remaining": data.get("remaining"), "error": data.get("error"),
                "weather_devices": len(data.get("devices", {})), "blocked_slots": data.get("blocked_slots", [])}


class WeatherSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key, data, metric):
        super().__init__(coordinator)
        self.key = key
        self.metric = metric
        self._attr_unique_id = f"futurehome_zigbee_{key}_{metric}"
        self._attr_name, self._attr_device_class, self._attr_native_unit_of_measurement = METRICS[metric]
        if metric != "last_seen":
            self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)},
            name=f"Aqara Weather {data['slot']}", manufacturer="Aqara", model="WSDCGQ11LM",
            via_device=(DOMAIN, "hub"),
        )

    @property
    def reading(self):
        data = self.coordinator.data.get("devices", {}).get(self.key, {})
        if data.get("blocked"):
            return None
        return data.get(self.metric)

    @property
    def available(self):
        return super().available and self.reading is not None

    @property
    def native_value(self):
        value = self.reading
        if self.metric == "last_seen" and value:
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return None
        return value


class DanalockSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _attr_device_info = DANALOCK_DEVICE

    def __init__(self, coordinator, metric):
        super().__init__(coordinator)
        self.metric = metric
        self._attr_unique_id = f"futurehome_zigbee_danalock_v3_{metric}"
        if metric == "battery":
            self._attr_name = "Battery"
            self._attr_suggested_object_id = "danalock_v3_zigbee_battery"
            self._attr_device_class = SensorDeviceClass.BATTERY
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_state_class = SensorStateClass.MEASUREMENT
        else:
            self._attr_name = "Last seen"
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def reading(self):
        return self.coordinator.data.get("danalock") or {}

    @property
    def available(self):
        return super().available and self.reading.get("available", False) and self.reading.get(self.metric) is not None

    @property
    def native_value(self):
        value = self.reading.get(self.metric)
        return datetime.fromisoformat(value) if self.metric == "last_seen" and value else value
