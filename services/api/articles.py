"""Read public publisher pages on demand, without credentials or browser cookies."""
import asyncio
import ipaddress
import socket
from urllib.parse import urljoin

import httpx
from trafilatura import extract


async def public_page(link: str) -> tuple[str, str]:
    # Validate every redirect and connect to the checked address, retaining TLS SNI.
    for _ in range(5):
        url = httpx.URL(link)
        if (url.scheme != "https" or url.port not in (None, 443) or url.userinfo
                or not url.host or url.host.endswith(".local")):
            return "", "Only public HTTPS publisher pages are supported."
        host = url.raw_host.decode("ascii")
        try:
            addresses = [ipaddress.IPv4Address(host)]
        except ValueError:
            records = await asyncio.get_running_loop().getaddrinfo(
                host, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)
            addresses = [ipaddress.ip_address(r[4][0]) for r in records]
        if not addresses or any(not ip.is_global or ip.is_multicast for ip in addresses):
            return "", "Publisher address unavailable."
        headers = {"Host": host, "User-Agent": "MarketSentiment/1.0 (personal article reader)",
                   "Accept": "text/html", "Accept-Encoding": "identity"}
        async with httpx.AsyncClient(timeout=7, trust_env=False) as client:
            async with client.stream("GET", url.copy_with(host=str(addresses[0])),
                                     headers=headers, extensions={"sni_hostname": host}) as response:
                if response.is_redirect:
                    link = urljoin(str(url), response.headers["location"])
                    continue
                if response.status_code != 200:
                    return "", f"Publisher returned HTTP {response.status_code}."
                if "text/html" not in response.headers.get("content-type", ""):
                    return "", "Publisher did not return an HTML article."
                if host in {"news.google.com", "consent.google.com", "accounts.google.com"}:
                    return "", "The news aggregator did not link directly to the article."
                page = bytearray()
                async for chunk in response.aiter_bytes():
                    page.extend(chunk)
                    if len(page) > 3_000_000:
                        return "", "Publisher page exceeded the download limit."
        text = await asyncio.to_thread(extract, bytes(page), include_comments=False,
                                       include_tables=True, favor_precision=True)
        if not text or len(text.split()) < 65 or any(marker in text.lower() for marker in (
                "verify you are human", "enable javascript and cookies", "sign in to continue",
                "subscribe to continue", "access denied", "are you a robot", "captcha")):
            return "", "No readable article found on the publisher page."
        return text[:40000], "Article truncated at 40,000 characters." if len(text) > 40000 else ""
    return "", "Too many publisher redirects."


async def read_article(link):
    try:
        return await asyncio.wait_for(public_page(link), timeout=12)
    except (TimeoutError, asyncio.TimeoutError, OSError, httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError):
        return "", "Could not retrieve the publisher page."
