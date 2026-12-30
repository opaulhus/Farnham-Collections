"""One-time wizard for the existing local calendar."""
from __future__ import annotations
try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import entity_registry as er, selector
from .const import DOMAIN, TITLE, DEFAULT_ENTITY


class FarnhamFlow(config_entries.ConfigFlow,domain=DOMAIN):
    VERSION=1

    async def async_step_user(self,user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors={}
        if user_input is not None:
            entity=user_input["calendar"]
            record=er.async_get(self.hass).async_get(entity)
            state=self.hass.states.get(entity)
            if not record or record.platform!="local_calendar":
                errors["calendar"]="not_local"
            elif not state or state.state in ("unknown","unavailable"):
                errors["calendar"]="not_ready"
            else:
                return self.async_create_entry(
                    title=TITLE,
                    data={"calendar":entity, "registry_id":record.id},
                    options={"auto_add":user_input["auto_add"]})
        defaults=user_input or {}
        schema=vol.Schema({
            vol.Required("calendar",default=defaults.get("calendar",DEFAULT_ENTITY)):
                selector.EntitySelector(selector.EntitySelectorConfig(domain="calendar", integration="local_calendar")),
            vol.Required("auto_add",default=defaults.get("auto_add",True)):selector.BooleanSelector()
        })
        return self.async_show_form(step_id="user",data_schema=schema,errors=errors)
