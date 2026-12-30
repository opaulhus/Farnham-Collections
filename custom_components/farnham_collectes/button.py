"""Run an immediate check including an unconditional PDF fetch."""
from homeassistant.components.button import ButtonEntity
from .entity import FarnhamEntity


async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([Check(entry.runtime_data,"check_now","mdi:calendar-refresh")])


class Check(FarnhamEntity,ButtonEntity):
    async def async_press(self):
        self.manager.schedule(force=True)
