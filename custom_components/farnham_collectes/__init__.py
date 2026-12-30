"""Farnham Sector C collection updates for an existing Local Calendar."""
from __future__ import annotations

import asyncio
from datetime import timedelta
import logging

from homeassistant.components import persistent_notification
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PLATFORMS, TITLE
from .municipal import PAGE, Review
from .source import schedules
from .sync import reconcile

_LOGGER = logging.getLogger(__name__)


class Manager:
    def __init__(self,hass,entry):
        self.hass=hass
        self.entry=entry
        self.storage=Store(hass,1,f"{DOMAIN}.{entry.entry_id}")
        self.cache={}
        self.report={}
        self.listeners=set()
        self.lock=asyncio.Lock()
        self.stopped=False
        self.queued=False
        self.task=None

    @property
    def automatic(self):
        return self.entry.options.get("auto_add",True)

    def emit(self):
        for fn in tuple(self.listeners):
            fn()

    @callback
    def schedule(self,_time=None,*,force=False):
        if self.stopped:
            return
        if self.task is not None and not self.task.done():
            if force:
                self.queued=True
            return
        self.task=self.entry.async_create_background_task(
            self.hass,self.worker(force),"Farnham municipal calendar check",eager_start=False)

    async def worker(self,force):
        async with self.lock:
            while not self.stopped:
                self.queued=False
                await self.check(force)
                if not self.queued:
                    break
                force=True

    def target(self):
        record=er.async_get(self.hass).async_get(self.entry.data["registry_id"])
        if not record or record.platform!="local_calendar" or not record.entity_id.startswith("calendar."):
            raise Review("The selected Local Calendar is missing. Check its integration.")
        state=self.hass.states.get(record.entity_id)
        if not state or state.state in ("unavailable","unknown"):
            raise Review(f"{record.entity_id} is unavailable. Enable it and press Check now.")
        return record.entity_id

    def notify(self,section,title,description):
        persistent_notification.async_create(
            self.hass,description+"\n\n[Open Farnham’s calendar]("+PAGE+")",
            title=f"Farnham · {title}",notification_id=f"{DOMAIN}_{section}")

    async def check(self,force):
        now=dt_util.now()
        today=now.date()
        auto_at_start=self.automatic
        report=self.report={
            "status":"Checking", "target":self.entry.data["calendar"],
            "checked_at":now.isoformat(), "published_through":None, "matched":0,
            "added":[], "pending":[], "conflicts":[], "sources":[], "message":None,
        }
        self.emit()
        try:
            entity=report["target"]=self.target()
            issues,docs=await schedules(self.hass,async_get_clientsession(self.hass),
                                        today,self.cache,force)
            if self.stopped:
                return
            self.cache=docs
            await self.storage.async_save({"editions":docs})

            def verify():
                if self.stopped or self.target()!=entity:
                    raise Review("Calendar changed during this check. Please try again.")

            def enabled():
                return auto_at_start and self.automatic and not self.stopped

            status=await reconcile(self.hass,entity,issues,docs,today,now.tzinfo,
                                   enabled,verify,report)
            if self.stopped:
                return
            report["status"]=status
            persistent_notification.async_dismiss(self.hass,DOMAIN+"_review")
            if report["added"]:
                total=len(report["added"])
                self.notify("new",f"{total} pickup dates added",
                            f"Updated `{entity}` through {report['published_through']}.\n\n"+
                            "\n".join("- "+v for v in report["added"]))
            if status=="Preview":
                self.notify("preview","Pickups ready for review",
                            "Turn on **Automatically add pickups** to add the missing dates.\n\n"+
                            "\n".join("- "+v for v in report["pending"]))
            else:
                persistent_notification.async_dismiss(self.hass,DOMAIN+"_preview")
            if issues[-1].end<=today+timedelta(days=14):
                report["message"]="The next edition is due soon. Automatic checks will continue."
                self.notify("due","Next edition pending",
                            f"The last published period ends {report['published_through']}. "
                            "Checks will continue daily.")
            else:
                persistent_notification.async_dismiss(self.hass,DOMAIN+"_due")
        except Exception as err:
            if self.stopped:
                return
            if isinstance(err,Review):
                reason=str(err)
                _LOGGER.warning("Farnham calendar: %s",reason)
            else:
                _LOGGER.exception("Farnham collection check failed")
                reason=f"{type(err).__name__} during the calendar check. See Home Assistant logs."
            report["status"]="Review needed"
            report["message"]=reason
            self.notify("review","Check the collection calendar",
                        reason+f"\n\n{len(report['added'])} additions reported this run. "
                        "No events were deleted. Press **Check now** to retry.")
        finally:
            if not self.stopped:
                self.emit()


async def async_setup_entry(hass,entry):
    manager=entry.runtime_data=Manager(hass,entry)
    saved=await manager.storage.async_load() or {}
    manager.cache=saved.get("editions",{})
    await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
    entry.async_on_unload(async_at_started(hass,manager.schedule))
    entry.async_on_unload(async_track_time_change(hass,manager.schedule,
                                                hour=9,minute=0,second=0))
    return True


async def async_unload_entry(hass,entry):
    manager=entry.runtime_data
    manager.stopped=True
    if await hass.config_entries.async_unload_platforms(entry,PLATFORMS):
        return True
    manager.stopped=False
    return False


async def async_remove_entry(hass,entry):
    await Store(hass,1,f"{DOMAIN}.{entry.entry_id}").async_remove()
    for key in ("review","preview","due","new"):
        persistent_notification.async_dismiss(hass,f"{DOMAIN}_{key}")
