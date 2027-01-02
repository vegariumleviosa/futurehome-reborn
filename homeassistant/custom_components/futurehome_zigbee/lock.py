"""Danalock V3 preview entity. State is never optimistic."""
import asyncio
import aiohttp
from homeassistant.components.lock import LockEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

DANALOCK_DEVICE = DeviceInfo(identifiers={(DOMAIN,'danalock_v3')}, name='Danalock V3 Zigbee', manufacturer='Danalock',model='V3-BTZBE',via_device=(DOMAIN,'hub'))

async def async_setup_entry(hass, entry, async_add_entities):
    coordinator=entry.runtime_data
    if coordinator.data.get('danalock') is not None:
        async_add_entities([DanalockEntity(coordinator)])

class DanalockEntity(CoordinatorEntity,LockEntity):
    _attr_has_entity_name=True
    _attr_name=None
    _attr_unique_id='futurehome_zigbee_danalock_v3'
    _attr_suggested_object_id='danalock_v3_zigbee'
    _attr_device_info=DANALOCK_DEVICE
    def __init__(self,coordinator):
        super().__init__(coordinator)
        self._operation=asyncio.Lock()

    @property
    def reading(self): return self.coordinator.data.get('danalock') or {}
    @property
    def available(self): return super().available and self.reading.get('available',False)
    @property
    def is_locked(self):
        state=self.reading.get('state')
        return True if state==1 else False if state==2 else None
    @property
    def extra_state_attributes(self):
        return {'zigbee_slot':self.reading.get('slot'),'last_seen':self.reading.get('last_seen'),'bridge_error':self.reading.get('error')}
    async def _command(self,action):
        if self._operation.locked(): raise HomeAssistantError('A lock command is already in progress')
        async with self._operation:
            if not self.available: raise HomeAssistantError('Danalock identity or state unavailable')
            try:
                await self.coordinator.api.lock_action(action)
            except (aiohttp.ClientError,OSError,ValueError,TimeoutError) as exc:
                raise HomeAssistantError('Lock action not confirmed. Check the physical lock; no automatic retry.') from exc
            finally:
                await self.coordinator.async_request_refresh()
    async def async_lock(self,**kwargs): await self._command('lock')
    async def async_unlock(self,**kwargs): await self._command('unlock')
