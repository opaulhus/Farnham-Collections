"""Download only public Farnham documents, with bounded sizes and revalidation."""
from __future__ import annotations

import asyncio
from datetime import date, timedelta
import hashlib
from urllib.parse import urljoin
import aiohttp

from .municipal import PAGE, Review, discover, parse_pdf, safe_url


async def download(session, url, limit, previous=None):
    headers = {"Accept": "application/pdf,text/html;q=0.9"}
    if previous:
        if previous.get("etag"):
            headers["If-None-Match"] = previous["etag"]
        if previous.get("modified"):
            headers["If-Modified-Since"] = previous["modified"]
    for _ in range(4):
        if not safe_url(url):
            raise Review("The document link left the official Farnham site.")
        async with session.get(url, headers=headers, allow_redirects=False,
                               timeout=aiohttp.ClientTimeout(total=60)) as response:
            if response.status in (301,302,303,307,308) and "Location" in response.headers:
                url=urljoin(url,response.headers["Location"])
                continue
            if response.status==304 and previous:
                return None, {}
            if response.status!=200:
                raise Review(f"The city server returned HTTP {response.status}.")
            if (response.content_length or 0)>limit:
                raise Review("The municipal download is too large.")
            body=bytearray()
            async for chunk in response.content.iter_chunked(65536):
                if len(body)+len(chunk)>limit:
                    raise Review("The municipal download is too large.")
                body.extend(chunk)
            return bytes(body), {"etag":response.headers.get("ETag"),
                                 "modified":response.headers.get("Last-Modified")}
    raise Review("Too many redirects from the municipal calendar.")


async def schedules(hass, session, today, cache, force=False):
    """Return only after every applicable document passes verification."""
    async with asyncio.timeout(180):
        raw,_=await download(session,PAGE,2*1024*1024)
        issues=discover(raw.decode("utf-8",errors="replace"),today)
        docs={}
        for issue in issues:
            old=cache.get(issue.url)
            if old and old.get("start")!=issue.start.isoformat():
                old=None
            fresh = old and (today-date.fromisoformat(old["retrieved"])).days<7
            raw,meta=await download(session,issue.url,20*1024*1024,old if fresh and not force else None)
            if raw is None:
                docs[issue.url]=old
                continue
            digest=hashlib.sha256(raw).hexdigest()
            if old and old.get("digest")==digest and not force:
                rows=old["rows"]
            else:
                rows=await hass.async_add_executor_job(parse_pdf,raw,issue)
            docs[issue.url]={**meta,"start":issue.start.isoformat(),"digest":digest,
                             "retrieved":today.isoformat(),"rows":rows}
    return issues,docs
