"""Offline regression tests. No HA instance, real services or private .ics required."""
from datetime import date, datetime, timedelta
import asyncio
from pathlib import Path
from types import ModuleType, SimpleNamespace
from zoneinfo import ZoneInfo
import os
import sys
import unittest

# Load pure modules as a package, without Home Assistant imports.
PKG=Path(__file__).resolve().parents[1]/"custom_components"/"farnham_collectes"
package=ModuleType("subject")
package.__path__=[str(PKG)]
sys.modules["subject"]=package
from subject.municipal import discover, parse_pdf, PAGE, Review
from subject.sync import reconcile
from subject.source import schedules,download

ENTITY="calendar.garbage_collection"
TODAY=date(2026,12,30)
TZ=ZoneInfo("America/Toronto")
SECTOR_MAP = """<a href="https://ville.farnham.qc.ca/wp-content/uploads/2024/11/Carte-Ville-calendrier-V1-2025.pdf">Secteurs de collecte</a>"""
LINKS="""<a href="/wp-content/uploads/2026/11/Calendrier-Janvier-avril-2027.pdf">
 <strong>Janvier à avril 2027</strong></a>
 <a href="https://ville.farnham.qc.ca/wp-content/uploads/2026/09/Calendrier-sept-dec-2026.pdf">
 Septembre à décembre 2026</a>"""
# Farnham includes the sector map in both desktop and mobile navigation.
CITY_PAGE = SECTOR_MAP * 2 + LINKS
ISSUES=discover(LINKS,TODAY)
JAN=ISSUES[1]
DATES={
    "Garbage (green bin)":"0127 0224 0324",
    "Garbage (green bin) + bulky items (recoverable)":"0421",
    "Recycling (blue bin)":"0105 0118 0201 0215 0301 0315 0330 0412 0426",
    "Compost (brown bin)":"0106 0119 0202 0216 0302 0316 0331 0413 0427",
    "Christmas tree pickup":"0107",
}
JANUARY={date.fromisoformat("2027"+d).isoformat():title for title,dates in DATES.items() for d in dates.split()}
FALL={
    "Compost (brown bin)":"0901 0909 0915 0922 0929 1014 1027 1110 1124 1208 1222",
    "Recycling (blue bin)":"0914 0928 1013 1026 1109 1123 1207 1221",
    "Garbage (green bin)":"0910 0923 1007 1216 1230",
    "Garbage (green bin) + Leaves (paper bags)":"1021 1118",
}
AUTUMN={date.fromisoformat("2026"+d).isoformat():title for title,dates in FALL.items() for d in dates.split()}
DOCS={ISSUES[0].url:{"rows":AUTUMN},JAN.url:{"rows":JANUARY}}
PDF_DIR=os.environ.get("FARNHAM_PDFS")


class FakeHA:
    def __init__(self, events=None):
        self.services=self
        self.out=[]
        self.events=[{"start":day,"summary":title} for day,title in (events or {}).items()]
        self.fail_at=-1
        self.bad_read=False
        self.omit=False

    async def async_add_executor_job(self,fn,*args):
        return await asyncio.to_thread(fn,*args)

    async def async_call(self,domain,action,data,*,target,blocking,return_response=False):
        assert domain=="calendar" and target=={"entity_id":ENTITY} and blocking
        if action=="get_events":
            assert return_response
            if self.bad_read:
                return {}
            lo,hi=data["start_date_time"],data["end_date_time"]
            assert datetime.fromisoformat(lo).tzinfo and datetime.fromisoformat(hi).tzinfo
            return {ENTITY:{"events":[r for r in self.events if lo[:10]<=r["start"][:10]<hi[:10]]}}
        assert action=="create_event" and not return_response
        key=data["start_date"]
        assert date.fromisoformat(key)+timedelta(days=1)==date.fromisoformat(data["end_date"])
        if len(self.out)==self.fail_at:
            raise RuntimeError("interrupted")
        self.out.append(key)
        if not self.omit:
            self.events.append({"start":key,"summary":data["summary"]})


class Response:
    def __init__(self,data=b"",status=200,headers=None):
        self.content=self
        self.raw=data
        self.status=status
        self.headers=headers or {}
        self.content_length=len(data)
    async def __aenter__(self):
        return self
    async def __aexit__(self,*args):
        return False
    async def iter_chunked(self,n):
        for i in range(0,len(self.raw),n):
            yield self.raw[i:i+n]


class Session:
    def __init__(self,responses):
        self.responses=responses
        self.calls=[]
    def get(self,url,**kwargs):
        assert kwargs["allow_redirects"] is False
        self.calls.append((url,kwargs["headers"]))
        return self.responses[url]


class TestSync(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.hass=FakeHA(AUTUMN)
        self.report={}
    async def run_once(self,auto=True,docs=DOCS,today=TODAY):
        return await reconcile(self.hass,ENTITY,ISSUES,docs,today,TZ,lambda:auto,lambda:None,self.report)

    async def test_add_and_rerun(self):
        self.assertEqual(await self.run_once(),"Updated")
        self.assertEqual(self.hass.out,sorted(JANUARY))
        self.assertEqual(len(self.hass.events),49)
        self.assertEqual(await self.run_once(),"Up to date")
        self.assertEqual(self.report["added"],[])
        self.assertEqual(self.report["published_through"],"2027-04-30")
        self.assertEqual(len(self.hass.out),23)

    async def test_no_change_for_current_user(self):
        self.hass=FakeHA({**AUTUMN,**JANUARY})
        self.assertEqual(await self.run_once(),"Up to date")
        self.assertFalse(self.hass.out)
        self.assertEqual(self.report["matched"],24)

    async def test_preview(self):
        self.assertEqual(await self.run_once(False),"Preview")
        self.assertEqual(len(self.report["pending"]),23)
        self.assertFalse(self.hass.out)

    async def test_resume(self):
        self.hass.fail_at=8
        with self.assertRaises(RuntimeError):
            await self.run_once()
        self.hass.fail_at=-1
        await self.run_once()
        self.assertEqual(len(self.hass.out),len(set(self.hass.out)))
        self.assertEqual(len(self.report["added"]),15)

    async def test_skip_past(self):
        await self.run_once(today=date(2027,3,30))
        self.assertEqual(self.hass.out,[day for day in sorted(JANUARY) if day>="2027-03-30"])

    async def test_collision(self):
        self.hass.events.append({"start":"2027-04-21","summary":"Private reminder"})
        with self.assertRaises(Review):
            await self.run_once()
        self.assertFalse(self.hass.out)
        self.assertEqual(self.report["conflicts"],["2027-04-21"])

    async def test_moved_pickup(self):
        self.hass.events.append({"start":"2027-03-29","summary":"Recycling (blue bin)"})
        with self.assertRaises(Review):
            await self.run_once()
        self.assertFalse(self.hass.out)

    async def test_bad_reads(self):
        self.hass.bad_read=True
        with self.assertRaises(Review):
            await self.run_once()
        self.assertFalse(self.hass.out)

    async def test_writes_are_verified(self):
        self.hass.omit=True
        with self.assertRaises(Review):
            await self.run_once()

    def test_discover_next(self):
        page=LINKS+"""<a href="/wp-content/uploads/2027/04/Calendrier-mai-aout-2027.pdf?v=3">Mai à août 2027</a>"""
        docs=discover(page,date(2027,4,27))
        self.assertEqual(len(docs),2)
        self.assertEqual(docs[-1].end,date(2027,9,1))
        self.assertEqual(len(discover(page,date(2027,5,2))),1)
        self.assertEqual(len(discover(LINKS+LINKS,TODAY)),2)

    def test_navigation_map_does_not_block_calendar(self):
        self.assertEqual(discover(CITY_PAGE, TODAY), ISSUES)
        self.assertEqual(discover(CITY_PAGE, date(2027, 1, 1)), [JAN])
        updated_map = SECTOR_MAP.replace("2025", "2027").replace("Secteurs de collecte", "")
        self.assertEqual(discover(LINKS + updated_map, TODAY), ISSUES)

    def test_map_alone_is_not_a_calendar(self):
        with self.assertRaisesRegex(Review, "No current or upcoming"):
            discover(SECTOR_MAP, TODAY)

    def test_unknown_schedule_still_requires_review(self):
        unknown = '<a href="/Calendrier-municipal-2027.pdf">Calendrier municipal 2027</a>'
        with self.assertRaisesRegex(Review, "Calendrier-municipal-2027.pdf"):
            discover(CITY_PAGE + unknown, TODAY)

    def test_link_mismatch_and_stale_page(self):
        for html in (LINKS.replace("avril 2027","avril 2028"),"",'<a href="https://example.org/Calendrier-mai-aout-2027.pdf">Mai à août 2027</a>'):
            with self.assertRaises(Review):
                discover(html,TODAY)
        with self.assertRaises(Review):
            discover(LINKS,date(2027,5,10))

    async def test_failed_download(self):
        for r in (Response(status=404),Response(status=302,headers={"Location":"https://unrelated.example/test"}),Response(b"abcde")):
            with self.assertRaises(Review):
                await download(Session({PAGE:r}),PAGE,4)

    def test_bad_data(self):
        with self.assertRaises(Review):
            parse_pdf(b"This is not a PDF",JAN)

    @unittest.skipUnless(PDF_DIR,"Set FARNHAM_PDFS to a folder with jan.pdf and sep.pdf")
    async def test_real_editions_and_cache(self):
        session=Session({PAGE:Response(CITY_PAGE.encode())})
        for issue,name in zip(ISSUES,("sep","jan")):
            session.responses[issue.url]=Response((Path(PDF_DIR)/(name+".pdf")).read_bytes(),headers={"ETag":'"test"'})
        issues,cache=await schedules(self.hass,session,TODAY,{})
        self.assertEqual(issues,ISSUES)
        for issue in issues:
            self.assertEqual(cache[issue.url]["rows"],DOCS[issue.url]["rows"])
            session.responses[issue.url]=Response(status=304)
        _,cached=await schedules(self.hass,session,TODAY,cache)
        self.assertEqual(cached,cache)
        self.assertIn("If-None-Match",session.calls[-1][1])
        self.assertEqual(await self.run_once(docs=cached),"Updated")
        self.assertEqual(await self.run_once(docs=cached),"Up to date")

    @unittest.skipUnless(PDF_DIR,"Official PDF fixture required")
    def test_wrong_year(self):
        wrong=type(JAN)(date(2038,1,1),date(2038,5,1),JAN.url)
        with self.assertRaises(Review):
            parse_pdf((Path(PDF_DIR)/"jan.pdf").read_bytes(),wrong)

if __name__=="__main__":
    unittest.main()
