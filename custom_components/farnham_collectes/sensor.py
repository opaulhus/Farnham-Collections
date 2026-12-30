"""Show the last result, check time and end of published coverage."""
from datetime import date,datetime
from homeassistant.components.sensor import SensorDeviceClass,SensorEntity
from .entity import FarnhamEntity


async def async_setup_entry(hass,entry,async_add_entities):
    obj=entry.runtime_data
    async_add_entities([
        Status(obj,"status","mdi:calendar-sync"),
        Through(obj,"published_through","mdi:calendar-end"),
        LastCheck(obj,"last_check","mdi:clock-check-outline")])


class Status(FarnhamEntity,SensorEntity):
    @property
    def native_value(self):
        return self.manager.report.get("status","Waiting")

    @property
    def extra_state_attributes(self):
        attrs=self.manager.report
        return {"sector":"C","auto_add":self.manager.automatic,
                "added_count":len(attrs.get("added",[])),
                "pending_count":len(attrs.get("pending",[])),
                **{k:list(v) if isinstance(v,list) else v for k,v in attrs.items() if k!="status"}}


class Through(FarnhamEntity,SensorEntity):
    _attr_device_class=SensorDeviceClass.DATE

    @property
    def native_value(self):
        val=self.manager.report.get("published_through")
        return date.fromisoformat(val) if val else None


class LastCheck(FarnhamEntity,SensorEntity):
    _attr_device_class=SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self):
        val=self.manager.report.get("checked_at")
        return datetime.fromisoformat(val) if val else None
