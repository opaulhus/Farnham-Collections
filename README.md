# Farnham Collections · Sector C

Farnham Collections adds missing Sector C pickups from [Farnham’s municipal calendar](https://ville.farnham.qc.ca/ville/informations/calendrier-municipal/) to an existing Home Assistant Local Calendar. It checks daily and flags conflicting dates for review.

Version 1.0.1 targets Home Assistant Core 2026.12. Setup and controls are available in English and French. Pickup titles are in English.

### Updating from 1.0.0

Version 1.0.1 skips the sector map linked in Farnham’s menus. The map’s filename triggered an “Unrecognized municipal calendar link” alert before the integration could read the pickup schedules. Update or redownload the integration in HACS, then restart Home Assistant. Keep your current integration and calendar settings. The next successful check clears the alert.

## Install with HACS

1. Back up your existing Local Calendar and leave the ICS file in place.
2. [Open this repository in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=opaulhus&repository=Farnham-Collections&category=integration). Alternatively, open **HACS → ⋮ → Custom repositories**, enter `https://github.com/opaulhus/Farnham-Collections`, choose **Integration** and click **Add**.
3. Download **Farnham Collections** in HACS and restart Home Assistant.

## Manual installation

Back up your calendar. Download the [source ZIP](https://github.com/opaulhus/Farnham-Collections/archive/refs/heads/main.zip), extract it and copy only the `custom_components/farnham_collectes` folder into `/config/custom_components/`. Confirm that `/config/custom_components/farnham_collectes/manifest.json` exists. Leave the existing ICS file in place and restart Home Assistant.

## Set up the calendar

1. Go to **Settings → Devices & services → Add integration → Farnham Collections**. If it does not appear after the restart, refresh your browser.
2. Select the existing Local Calendar, for example `calendar.garbage_collection`. Leave **Automatically add pickups** on for automatic updates or turn it off for a preview.

Home Assistant installs the declared pypdf dependency when it sets up the integration. Internet access is required for the first installation and for the municipal website. No API key, YAML, separate calendar or separate server is required.

## Check the first run

Open the Farnham Collections device under **Settings → Devices & services**. The first check runs automatically. Press **Check now** for a fresh download. With the existing complete schedule through April 2027, expect **Up to date**, zero additions and **Published through** April 30, 2027 while that edition is current. April 27 is the last actual pickup in the edition.

- **Sync status** shows the current result. Its attributes include the calendar entity, source links, matching entries, additions, pending dates, conflicts and the latest message.
- **Last check** is the most recent attempt, including unsuccessful attempts.
- **Published through** is the end of the last verified municipal edition in the current check. It is not the last event date or a promise that future editions will have the same format.
- **Automatically add pickups** off keeps the daily checks running in preview mode. Turning it on triggers another check and applies eligible dates.
- **Check now** bypasses conditional downloads. It respects the switch.

## Operation and limits

Checks run on setup, at Home Assistant startup and at **09:00 in Home Assistant's local time**. Use America/Toronto for Farnham. The integration looks for four-month PDF links on [Farnham's municipal calendar](https://ville.farnham.qc.ca/ville/informations/calendrier-municipal/). It checks current and upcoming editions. The municipal website receives normal web requests. Your calendar data stays in Home Assistant. The integration caches validated public dates and HTTP validators locally, periodically re-fetches the PDFs, and checks the calendar even when the source is unchanged.

The reader checks the printed period, month titles, day grid, weekdays, colours, symbol shapes, sector letters and consistency between sectors. It handles garbage, recycling, compost, leaves, trees and recoverable bulky items. Multiple pickups on one day use a single combined event. It uses the printed dates, including holiday shifts. The actual May–August 2027 issue has not been tested. A new layout, unfamiliar icon, changed publication link or irregular collection pattern may require a parser update. A change outside the recognized grid or a separate city announcement could be missed. Use the city notice as the authority.

The integration calls Home Assistant's **calendar.get_events** and **calendar.create_event** actions. Local Calendar persists events to the existing ICS file. It never edits the file directly or removes events. It checks today and later dates, skips matches, and does not import historical dates. A missing future event that you delete manually can be added again on a later run. Turn off automatic additions before intentionally diverging from the source.

Preflight conflicts, such as different pickups already on a date or a recognized pickup missing from the new edition, pause additions for review. Check the city's calendar, correct the affected date in Home Assistant if appropriate, and press **Check now**. Do the same after a network or calendar error. Writes are sequential, not transactional. If interrupted, the next check compares the calendar again. Avoid changing the same dates manually while a check is running.

Home Assistant notifications report additions, previews with pending dates, errors, or a publication window expiring within two weeks. If a new issue cannot be read, the app does not guess dates. Removing **Farnham Collections** stops the checks and removes its cache. The Local Calendar and its events remain.

## Verification for maintainers

The repository includes offline tests in `tests/`. Run `python -m unittest discover -s tests -v` with Python 3.12+, aiohttp, Pillow 13 and pypdf 6.21.4. To exercise the two real editions, set the environment variable `FARNHAM_PDFS` to a folder with the two official files saved as `sep.pdf` and `jan.pdf`. No private calendar file is required.

- [September–December 2026](https://ville.farnham.qc.ca/wp-content/uploads/2026/09/Calendrier-sept-dec-2026.pdf)
- [January–April 2027](https://ville.farnham.qc.ca/wp-content/uploads/2026/11/Calendrier-Janvier-avril-2027.pdf)
- [Local Calendar](https://www.home-assistant.io/integrations/local_calendar/)
- [Calendar actions](https://www.home-assistant.io/integrations/calendar/)

Tested against both published PDF files and simulated Home Assistant calls. The integration has not been run on a live Home Assistant installation.
