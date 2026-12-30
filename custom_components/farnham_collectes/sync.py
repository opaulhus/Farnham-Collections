"""Append confirmed pickups using the Local Calendar entity's own write path."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from .municipal import NAMES, PAGE, Review, ascii_text


def normalized(title):
    return ascii_text(title or "")


def pickup(title):
    text = normalized(title)
    return any(normalized(label) in text for label in NAMES.values())


def inspect_days(events, expected, start, end):
    """Separate missing dates from possible corrections or collisions."""
    occupied=defaultdict(list)
    for event in events:
        if not isinstance(event,dict) or not event.get("start") or "summary" not in event:
            raise Review("Incomplete calendar response. Check the Local Calendar entry.")
        key=date.fromisoformat(str(event["start"])[:10]).isoformat()
        if start<=key<end:
            occupied[key].append(event["summary"])
    conflicts=[]
    add={}
    for day,title in expected.items():
        existing=occupied.get(day,[])
        matching=[t for t in existing if normalized(t)==normalized(title)]
        if not existing:
            add[day]=title
        elif len(matching)!=1 or any(pickup(t) and t not in matching for t in existing):
            conflicts.append(day)
    for day,titles in occupied.items():
        if day not in expected and any(pickup(t) for t in titles):
            conflicts.append(day)
    return add,sorted(set(conflicts))


async def read_events(hass,entity,start,end,tz):
    result = await hass.services.async_call(
        "calendar","get_events",
        {"start_date_time":datetime.combine(start,time.min,tzinfo=tz).isoformat(),
         "end_date_time":datetime.combine(end,time.min,tzinfo=tz).isoformat()},
        target={"entity_id":entity}, blocking=True, return_response=True)
    if not isinstance(result,dict) or not isinstance(result.get(entity),dict):
        raise Review(f"Home Assistant did not return {entity}.")
    events=result[entity].get("events")
    if not isinstance(events,list):
        raise Review("Could not read the existing pickups. No blind imports.")
    return events


async def reconcile(hass,entity,issues,docs,today,tz,enabled,check_target,report):
    """Compare all issues before writes. Never delete, change or backfill."""
    planned={}
    conflicts=[]
    report["pending"]=[]
    report["conflicts"]=[]
    report["added"]=[]
    report["published_through"]=(issues[-1].end-timedelta(days=1)).isoformat()
    report["matched"]=0
    report["sources"]=[issue.url for issue in issues]
    ranges=[]
    for issue in issues:
        begin=max(today,issue.start)
        if begin>=issue.end:
            continue
        check_target()
        expected={d:t for d,t in docs[issue.url]["rows"].items()
                  if begin.isoformat()<=d<issue.end.isoformat()}
        current=await read_events(hass,entity,begin,issue.end,tz)
        pending,clashes=inspect_days(current,expected,begin.isoformat(),issue.end.isoformat())
        report["matched"]+=len(set(expected)-set(pending)-set(clashes))
        conflicts.extend(clashes)
        planned.update(pending)
        ranges.append((begin,issue.end,expected))
    report["pending"]=[f"{day} · {title}" for day,title in sorted(planned.items())]
    report["conflicts"]=sorted(set(conflicts))
    if conflicts:
        raise Review("Calendar and municipal schedule differ on " +
                     ", ".join(report["conflicts"][:6]) + ". Compare these dates before syncing.")
    if not planned:
        return "Up to date"
    if not enabled():
        return "Preview"
    for key,title in sorted(planned.items()):
        if not enabled():
            return "Preview"
        check_target()
        day=date.fromisoformat(key)
        tomorrow=day+timedelta(days=1)
        # Close the gap between the initial read and this write as much as possible.
        current=await read_events(hass,entity,day,tomorrow,tz)
        missing,changed=inspect_days(current,{key:title},key,tomorrow.isoformat())
        if changed:
            raise Review(f"The calendar changed at {key} during this check. Please review.")
        if missing:
            if not enabled():
                return "Preview"
            check_target()
            await hass.services.async_call(
                "calendar","create_event",
                {"summary":title, "start_date":key, "end_date":tomorrow.isoformat(),
                 "location":"Farnham, Quebec, Canada",
                 "description":f"Farnham Sector C municipal collection. {PAGE}"},
                target={"entity_id":entity},blocking=True)
            report["added"].append(f"{key} · {title}")
        report["pending"].remove(f"{key} · {title}")
    for begin,end,expected in ranges:
        check_target()
        actual=await read_events(hass,entity,begin,end,tz)
        missing,changed=inspect_days(actual,expected,begin.isoformat(),end.isoformat())
        if missing or changed:
            raise Review("The write could not be verified. Check Local Calendar before retrying.")
    return "Updated" if report["added"] else "Up to date"
