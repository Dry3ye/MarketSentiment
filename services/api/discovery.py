"""Event-specific public coverage and discussion, independent of AI availability."""
import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import re
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo
from xml.etree import ElementTree

import httpx

# Published dates from https://www.bls.gov/schedule/2026/12_sched.htm
# and https://www.bls.gov/schedule/2027/01_sched.htm. Never use poll time as release time.
BLS_DATES = {"2026-11": ("2026-12-10", "2026-12-04"),
             "2026-12": ("2027-01-13", "2027-01-08")}
RELEASES = {
    "cpi": ("US CPI inflation", "CPI inflation", r"\b(cpi|consumer prices?|consumer price index)\b"),
    "ahe": ("US average hourly earnings", "hourly earnings", r"hourly earnings|wage growth"),
    "nfp": ("US nonfarm payrolls", "payrolls", r"payrolls|jobs report|\bnfp\b"),
    "unemployment": ("US unemployment rate", "unemployment rate", r"unemployment|jobs report"),
    "pce": ("US PCE inflation", "PCE inflation", r"\bpce\b|personal consumption expenditures"),
    "gdp": ("US GDP growth", "US GDP", r"\bgdp\b|gross domestic product"),
}
STOP = set("the and with from after into over about this that amid more market markets stock stocks today latest news live update says report reports reuters cnbc bloomberg will could what why how for are has its but not was than their have prices price".split())


def release_metadata(event):
    result = dict(series=event.series_id, period=event.period, unit=event.unit, actual=event.actual,
                  previous=event.previous, forecast=event.forecast, source=event.source)
    if event.source == "bls" and event.period in BLS_DATES:
        cpi = event.series_id == "cpi"
        day = BLS_DATES[event.period][0 if cpi else 1]
        stamp = datetime.strptime(day, "%Y-%m-%d").strftime("%m%d%Y")
        result.update(date=day, url=f"https://www.bls.gov/news.release/archives/{'cpi' if cpi else 'empsit'}_{stamp}.htm")
    elif event.source == "fred":
        result["url"] = "https://fred.stlouisfed.org/series/PCEPI"
    elif event.source == "bea":
        result["url"] = "https://www.bea.gov/data/gdp/gross-domestic-product"
    return result


def terms(text):
    return list(dict.fromkeys(t for t in re.findall(r"[a-z][a-z0-9]{2,}", text.lower()) if t not in STOP))


def search_plan(story):
    release = story.release or {}
    series = release.get("series")
    if series in RELEASES:
        news, community, pattern = RELEASES[series]
        period = release["period"]
        month = datetime.strptime(period, "%Y-%m").strftime("%B") if "-" in period else period
        return news+" "+month, community, pattern
    if re.search(r"\bfomc\b|federal open market committee", story.headline, re.I):
        detail = "minutes" if "minutes" in story.headline.lower() else "statement"
        return "Federal Reserve FOMC "+detail, "FOMC "+detail, r"\bfomc\b|federal reserve"
    words = terms(story.headline.split(" - ")[0])[:5]
    return " ".join(words), " ".join(words[:2]), None


def match(text, pattern, keywords):
    if pattern:
        if re.search(r"\b(canada|canadian|uk|britain|british|australia|japan|china|india|eurozone)\b", text, re.I) and not re.search(r"\bu\.?s\b|america", text, re.I):
            return False
        return bool(re.search(pattern, text, re.I))
    words = set(terms(text))
    return len(words.intersection(keywords)) >= 2 and bool(words.intersection(keywords[:2]))


async def news_search(client, query, start, end):
    params = {"q": f"{query} after:{start} before:{end}", "hl":"en-US", "gl":"US", "ceid":"US:en"}
    r = await client.get("https://news.google.com/rss/search", params=params)
    r.raise_for_status()
    rows = []
    for node in ElementTree.fromstring(r.content).iter("item"):
        try:
            link = node.findtext("link", "")
            if urlsplit(link).scheme != "https":
                continue
            publisher = node.findtext("source") or "Google News"
            rows.append(dict(url=link, author=publisher, text=node.findtext("title", "").removesuffix(" - "+publisher),
                             date=parsedate_to_datetime(node.findtext("pubDate", "")).isoformat()))
        except (ValueError, TypeError):
            continue
    return rows


async def post_search(client, query, since, end):
    r = await client.get("https://api.bsky.app/xrpc/app.bsky.feed.searchPosts",
                         params={"q":query, "limit":80, "sort":"latest",
                                 "since":since, "until":end+"T00:00:00Z"})
    r.raise_for_status()
    rows = []
    for post in r.json().get("posts", []):
        record = post.get("record", {})
        uri = re.fullmatch(r"at://(did:[\w:.-]+)/app.bsky.feed.post/([\w.-]+)", post.get("uri", ""))
        if not uri or not record.get("text") or not record.get("createdAt") or post.get("labels"):
            continue
        text = record["text"]
        if re.search(r"telegram|whatsapp|join my|signal group|free signals|airdrop|crypto update|prediction market|year ending", text, re.I):
            continue
        rows.append(dict(text=text[:600], author="@"+post["author"]["handle"], date=record["createdAt"],
                         url=f"https://bsky.app/profile/{uri[1]}/post/{uri[2]}"))
    return rows


def select(rows, story, pattern, keywords, start, end, anchor):
    if not isinstance(rows, list):
        return []
    seen = {tuple(terms(story.headline)[:8])}
    selected, authors = [], set()
    ranked = []
    for row in rows:
        try:
            distance = abs((datetime.fromisoformat(row["date"][:10]).date()-anchor).days)
        except ValueError:
            continue
        relevant = len(set(terms(row["text"])).intersection(keywords))
        if row["author"].startswith("@"):
            # Prefer market reactions and first-person commentary to automated reposts.
            text = row["text"]
            if re.search(r"\b(nasdaq|gold|es_f|nq_f|gc_f|yields?|equities|stocks?|S&P)\b", text, re.I):
                relevant += 4
            if re.search(r"\b(i|my|think|believe|because|implies|suggests|despite|surprised|expect)\b", text, re.I):
                relevant += 3
            if re.search(r"news|bot|headlines|alerts", row["author"], re.I) or "BREAKING" in text:
                relevant -= 2
        ranked.append(((distance, -relevant), row))
    for _, row in sorted(ranked, key=lambda pair: pair[0]):
        key = tuple(terms(row["text"])[:8])
        if (key in seen or row["author"] in authors or row["url"] == story.source_url
                or not start <= row["date"][:10] < end or not match(row["text"], pattern, keywords)):
            continue
        if row["author"].startswith("@") and len(row["text"]) < 45:
            continue
        selected.append(row)
        seen.add(key)
        authors.add(row["author"])
        if len(selected) == 4:
            break
    return selected


async def discover(story):
    news, social, pattern = search_plan(story)
    if not social:
        return {}
    release = story.release or {}
    day = release.get("date")
    anchor = datetime.fromisoformat(day).date() if day else story.first_seen.date()
    lookback = 1 if day or not release else 21
    start = (anchor-timedelta(days=lookback)).isoformat()
    end = (min(datetime.now(timezone.utc).date(), anchor+timedelta(days=3))+timedelta(days=1)).isoformat()
    since = start+"T00:00:00Z"
    social_end = end
    if day:
        published = datetime.fromisoformat(day+"T08:30:00").replace(tzinfo=ZoneInfo("America/New_York"))
        since = published.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        social_end = (anchor+timedelta(days=1)).isoformat()
    async with httpx.AsyncClient(timeout=7) as client:
        news_rows, posts = await asyncio.gather(news_search(client, news, start, end),
                                                post_search(client, social, since, social_end),
                                                return_exceptions=True)
    start = day or start
    args = (story, pattern, terms(news), start, end, anchor)
    return dict(articles=select(news_rows, *args), posts=select(posts, story, pattern, terms(news), start, social_end, anchor),
                news_error=isinstance(news_rows, Exception), posts_error=isinstance(posts, Exception),
                x_search="https://x.com/search?"+urlencode({"q":f"{social} since:{start} until:{end} lang:en","f":"live"}))
