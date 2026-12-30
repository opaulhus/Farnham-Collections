"""Entities share a device and an in-memory status report."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN,TITLE
from .municipal import PAGE


class FarnhamEntity(Entity):
    _attr_should_poll=False
    _attr_has_entity_name=True

    def __init__(self,manager,key,icon):
        self.manager=manager
        self._attr_translation_key=key
        self._attr_unique_id=f"{manager.entry.entry_id}_{key}"
        self._attr_icon=icon
        self._attr_device_info=DeviceInfo(
            identifiers={(DOMAIN,manager.entry.entry_id)},name=TITLE,
            model="Sector C · Local Calendar",configuration_url=PAGE)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        listener=self.async_write_ha_state
        self.manager.listeners.add(listener)
        self.async_on_remove(lambda:self.manager.listeners.discard(listener))
