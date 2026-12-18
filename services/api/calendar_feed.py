"""Display-only US release schedule. Impact tiers are desk classifications."""
import asyncio
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx

# Published schedules, retained for when BLS blocks automated calendar access.
# https://www.bea.gov/news/schedule
# https://www.bls.gov/schedule/2027/01_sched.htm
RELEASES = [
    ("20261218T083000", "International transactions", "t2", "BEA"),
    ("20261223T083000", "GDP · Third estimate", "t1", "BEA"),
    ("20261223T083000", "Personal income & outlays · PCE", "t1", "BEA"),
    ("20270105T100000", "JOLTS job openings", "t2", "BLS"),
    ("20270108T083000", "Employment situation · NFP", "t1", "BLS"),
    ("20270113T083000", "Consumer price index", "t1", "BLS"),
    ("20270114T083000", "Producer price index", "t2", "BLS"),
    ("20270115T083000", "Import & export prices", "t2", "BLS"),
    ("20270129T083000", "Employment cost index", "t2", "BLS"),
]
BLS_TITLES = {
    "job openings and labor turnover": 3, "employment situation": 4,
    "consumer price index": 5, "producer price index": 6,
    "import and export price": 7, "employment cost index": 8,
}


def parse_bls(text):
    rows = []
    for block in re.split(r"BEGIN:VEVENT", re.sub(r"\r?\n[ \t]", "", text))[1:]:
        start = re.search(r"DTSTART[^:\n]*:(\d{8}T\d{6})(Z?)", block)
        title = re.search(r"SUMMARY:(.+)", block)
        if not start or not title or "STATUS:CANCELLED" in block:
            continue
        for term, index in BLS_TITLES.items():
            if term in title[1].lower():
                rows.append((start[1] + start[2], *RELEASES[index][1:]))
                break
    return rows


def serialize(rows):
    result = []
    for stamp, name, tier, source in rows:
        zone = timezone.utc if stamp.endswith("Z") else ZoneInfo("America/New_York")
        dt = datetime.strptime(stamp.rstrip("Z"), "%Y%m%dT%H%M%S").replace(tzinfo=zone)
        result.append(dict(id=source+name+stamp, name=name, tier=tier,
                           provider=source, release_time=dt.isoformat()))
    return result


async def refresh_schedule(app):
    app.state.schedule = serialize(RELEASES)
    while True:
        try:
            async with httpx.AsyncClient(timeout=12) as client:
                response = await client.get("https://www.bls.gov/schedule/news_release/bls.ics")
                response.raise_for_status()
            rows = parse_bls(response.text)
            if rows:
                covered = {(r[0][:6], r[1]) for r in rows}
                fallback = [r for r in RELEASES if (r[0][:6], r[1]) not in covered]
                app.state.schedule = serialize(fallback + rows)
        except (httpx.HTTPError, ValueError):
            pass  # retain the last usable calendar
        await asyncio.sleep(6 * 3600)
