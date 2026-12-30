"""Read Farnham's four-month editions. No recurrence or weekday predictions."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

PAGE = "https://ville.farnham.qc.ca/ville/informations/calendrier-municipal/"
HOSTS = {"ville.farnham.qc.ca", "www.ville.farnham.qc.ca"}
MONTHS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()
NAMES = {
    "waste": "Garbage (green bin)", "recycle": "Recycling (blue bin)",
    "organic": "Compost (brown bin)", "leaves": "Leaves (paper bags)",
    "tree": "Christmas tree pickup", "bulk": "bulky items (recoverable)",
}
SECTOR = "C"


class Review(ValueError):
    """A change needs human review before calendar writes."""


def ascii_text(s):
    plain = unicodedata.normalize("NFKD", s.casefold())
    return re.sub("[^a-z0-9]+", " ", "".join(c for c in plain if not unicodedata.combining(c))).strip()


def safe_url(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.netloc.lower() in HOSTS and "\\" not in url


def period(year, start):
    return date(year, start, 1), (date(year + 1, 1, 1) if start == 9 else date(year, start+4, 1))


@dataclass(frozen=True)
class Edition:
    start: date
    end: date  # exclusive
    url: str


def identify(text):
    words = ascii_text(text).split()
    years = {int(w) for w in words if re.fullmatch(r"20[0-9]{2}", w)}
    pairs = [(1, {"janvier","janv","jan"}, {"avril","avr"}),
             (5, {"mai"}, {"aout"}),
             (9, {"sep","sept","septembre"}, {"dec","decembre"})]
    found = [month for month, a, b in pairs if (a & set(words)) and (b & set(words))]
    if len(found) == len(years) == 1:
        return period(years.pop(),found[0])
    return None


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.href = None
        self.links = []
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, text):
        if self.href:
            self.label.append(text)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join(self.label)))
            self.href = None


def discover(html, today):
    parser = Links()
    parser.feed(html)
    parser.close()
    editions = {}
    for href,label in parser.links:
        parts = urlsplit(urljoin(PAGE,href.strip()))
        url = urlunsplit(parts._replace(fragment=""))
        path = unquote(parts.path)
        if not safe_url(url) or not path.lower().endswith(".pdf"):
            continue
        filename = path.rsplit("/",1)[-1]
        # Farnham links the sector map from both menus. Its filename also
        # contains "calendrier" and a year, even when the map is current.
        name = ascii_text(filename)
        if name.startswith(("carte ", "plan ")) or ascii_text(label) == "secteurs de collecte":
            continue
        byname, bytext = identify(filename), identify(label)
        if not byname and not bytext:
            if "calendrier" in name and "20" in filename:
                display = re.sub(r"[^\w. -]", "_", filename)[:120]
                raise Review(f"Unrecognized municipal calendar link ({display}). Check the city's calendar.")
            continue
        if byname and bytext and byname != bytext:
            raise Review("Calendar link and filename disagree.")
        start,end = bytext or byname
        if end <= today or start > today + timedelta(days=185):
            continue
        if start in editions and editions[start].url != url:
            raise Review(f"Two editions found for {start}.")
        editions[start] = Edition(start,end,url)
    if not editions:
        raise Review("No current or upcoming four-month calendar found.")
    return sorted(editions.values(), key=lambda e:e.start)


@lru_cache(maxsize=1)
def prototypes():
    # 32x40 binary silhouettes and mean foreground colours from known city symbols.
    lib=json.loads(Path(__file__).with_name("markers.json").read_text(encoding="utf8"))
    return [(key.split("."), rgb, int(mask,16)) for key,(rgb,mask) in lib.items()]


def classify(img):
    from PIL import Image
    rgba = img.convert("RGBA")
    im = Image.new("RGB", rgba.size, "white")
    im.paste(rgba,mask=rgba.getchannel("A"))
    reduced=im.resize((32,40),Image.Resampling.BOX)
    colors = reduced.get_flattened_data() if hasattr(reduced,"get_flattened_data") else list(reduced.getdata())
    shape = sum(1<<i for i,c in enumerate(colors) if min(c)<152)
    ink = [c for c in colors if min(c)<102 and max(c)-min(c)>50]
    rgb = [round(sum(ch)/len(ink)) for ch in zip(*ink)]
    candidates = []
    for (kind,zone),ref,bits in prototypes():
        if len(rgb) != len(ref) or any(abs(a-b)>40 for a,b in zip(ref,rgb)):
            continue
        candidates.append(((shape^bits).bit_count(),kind,zone))
    candidates.sort()
    if not candidates or candidates[0][0] > 30:
        raise Review("Unrecognized symbol in the pickup grid.")
    diff,kind,zone = candidates[0]
    if kind != "ignore" and len(candidates)>1 and candidates[1][0]-diff < 10:
        raise Review("Sector letter is ambiguous.")
    return kind,zone


def read_month(page, first, cache):
    """Match each embedded marker to the printed day, validated by weekday."""
    import calendar
    box = page.mediabox
    if page.rotation or abs(float(box.width)-612)>3 or abs(float(box.height)-792)>3:
        raise Review("Calendar paper size or orientation changed.")
    height = float(box.height)
    stamps, icons, titles = [], [], []
    resources = page["/Resources"].get("/XObject")
    if not resources:
        raise Review(f"No symbols in {first:%Y-%m}.")
    objects = resources.get_object()

    def word(s,cm,tm,font,size):
        label = ascii_text(s)
        scale = abs(tm[3]*cm[3]*size)
        x = tm[4]*cm[0] + tm[5]*cm[2] + cm[4]
        y = height - (tm[4]*cm[1] + tm[5]*cm[3] + cm[5])
        if scale >= 35 and label in MONTHS:
            titles.append(label)
        if 15 <= scale <= 21 and re.fullmatch(r"[1-9]|[12][0-9]|3[01]",label) and 155<y<735:
            stamps.append((int(label),x,y))

    def paint(op,args,cm,tm):
        if op!=b"Do" or args[0] not in objects:
            return
        key = args[0]
        obj = objects[key]
        if obj.get("/Subtype")!="/Image":
            return
        w,skew1,skew2,h,x,y=cm
        if not (10 <= abs(w) <= 46 and 10 <= abs(h) <= 46):
            return
        icons.append((key, x+w/2, height-y-h/2, w<=0 or h<=0 or abs(skew1)+abs(skew2)>0.5))

    text = page.extract_text(visitor_text=word,visitor_operand_before=paint)
    if titles != [MONTHS[first.month-1]]:
        raise Review(f"Month title does not match {first:%Y-%m}.")
    if first.month in (1,5,9):
        header = ascii_text(text)
        if "calendrier municipal" not in header or not re.search(
            rf"calendrier municipal .{{0,35}}?{MONTHS[first.month-1]} .{{0,18}}?{MONTHS[first.month+2]} {first.year}\b",header
        ):
            raise Review("Edition dates do not match the printed heading.")
    last=calendar.monthrange(first.year,first.month)[1]
    days={}
    for d,x,y in stamps:
        if d>last:
            continue
        day=date(first.year,first.month,d)
        col=(day.weekday()+1)%7
        if abs(x-(18+col*83.4))>9:
            continue  # faded dates from adjacent months
        if day in days and abs(days[day][1]-y)>8:
            raise Review(f"Ambiguous date {day}.")
        days[day]=(x,y)
    if len(days)!=last:
        raise Review(f"Could not verify all day cells for {first:%Y-%m}.")
    for day in sorted(days):
        if day==first:
            continue
        dy=days[day][1]-days[day-timedelta(days=1)][1]
        if not (30<dy<105 if day.weekday()==6 else abs(dy)<10):
            raise Review(f"Unexpected calendar rows for {day}.")
    result=[]
    for key,x,y,rotated in icons:
        cells = [day for day,(dx,dy) in days.items() if 11<x-dx<79 and abs(y-dy)<15]
        if not cells:
            continue
        if len(cells)!=1 or rotated:
            raise Review("Unclear location for a collection symbol.")
        obj=objects[key]
        if not (1 <= int(obj["/Width"]) <= 700 and 1 <= int(obj["/Height"]) <= 700):
            raise Review("Unexpected symbol resolution.")
        ref=obj.indirect_reference
        cachekey=(ref.idnum,ref.generation)
        if cachekey not in cache:
            try:
                cache[cachekey]=classify(page.images[key].image)
            except Review as err:
                raise Review(f"{cells[0]} — {err}") from err
        kind,zone=cache[cachekey]
        if kind != "ignore":
            result.append((cells[0],kind,zone))
    if len(result)!=len(set(result)):
        raise Review(f"Repeated pickup markers in {first:%Y-%m}.")
    return result


def parse_pdf(data,edition):
    from pypdf import PdfReader
    if not data.startswith(b"%PDF-") or len(data)>20*1024*1024:
        raise Review("Invalid or oversized document.")
    reader=PdfReader(BytesIO(data))
    if reader.is_encrypted or not 4<=len(reader.pages)<=16:
        raise Review("Unexpected municipal PDF format.")
    cache={}
    all_markers=[]
    for index in range(4):
        month=edition.start.replace(month=edition.start.month+index)
        markers=read_month(reader.pages[index],month,cache)
        for zone in "ABCD":
            counts=Counter(kind for _,kind,z in markers if z==zone)
            if not (1<=counts['recycle']<=3 and 1<=counts['organic']<=5 and 1<=counts['waste']<=3):
                raise Review(f"Unexpected pickup counts for sector {zone} in {month:%Y-%m}.")
        all_markers.extend(markers)
    for kind in NAMES:
        counts=[sum(1 for _,k,z in all_markers if k==kind and z==zone) for zone in 'ABCD']
        if max(counts)-min(counts)>1:
            raise Review(f"Inconsistent sector counts for {kind}.")
        # Collections normally cover all four sectors in one work week.
        # Partial weeks at the two publication boundaries can be legitimate.
        weeks=defaultdict(list)
        for day, marker, zone in all_markers:
            if marker==kind:
                weeks[day-timedelta(days=day.weekday())].append(zone)
        for monday,zones in weeks.items():
            if monday>=edition.start and monday+timedelta(days=4)<edition.end:
                if sorted(zones)!=list("ABCD"):
                    raise Review(f"Missing or repeated sector for {kind} in the week of {monday}.")
    by_day=defaultdict(set)
    for day, kind, zone in all_markers:
        if zone==SECTOR:
            by_day[day].add(kind)
    for kind,limit in (("waste",36),("organic",22),("recycle",21)):
        sequence=[edition.start-timedelta(days=1), *sorted(day for day in by_day if kind in by_day[day]), edition.end]
        if any((b-a).days>limit for a,b in zip(sequence,sequence[1:])):
            raise Review(f"Unexpected gap between {kind} pickups.")
    return {day.isoformat():" + ".join(name for kind,name in NAMES.items() if kind in kinds)
            for day,kinds in sorted(by_day.items())}
