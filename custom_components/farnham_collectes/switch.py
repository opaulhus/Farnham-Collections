"""Disable automatic writes while keeping discovery and previews active."""
from homeassistant.components.switch import SwitchEntity
from .entity import FarnhamEntity


async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([AutoAdd(entry.runtime_data,"auto_add","mdi:calendar-plus")])


class AutoAdd(FarnhamEntity,SwitchEntity):
    @property
    def is_on(self):
        return self.manager.automatic

    def _set(self,enabled):
        m=self.manager
        self.hass.config_entries.async_update_entry(m.entry,options={**m.entry.options,"auto_add":enabled})
        m.emit()
        m.schedule(force=True)

    async def async_turn_on(self,**kwargs):
        self._set(True)

    async def async_turn_off(self,**kwargs):
        self._set(False)
