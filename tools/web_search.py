"""Search with the configured provider and read a bounded set of public pages."""

import asyncio
import base64
import ipaddress
import json
import re
from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
from itertools import zip_longest
from typing import Literal
from xml.etree import ElementTree

import httpx

from ai_engine.byok_transport import PublicModelTransport
from ai_engine.config import AISettings

YANDEX_URL = "https://searchapi.api.cloud.yandex.net/v2/web/search"
TAVILY_URL = "https://api.tavily.com/search"
PAGE_LIMIT = 5
CANDIDATE_LIMIT = 10
MAX_PAGE_BYTES = 1_000_000
MAX_EXCERPT = 3_600
REDIRECTS = {301, 302, 303, 307, 308}
SearchStatus = Literal["ok", "partial", "empty", "unreadable", "unavailable", "unconfigured"]


@dataclass(frozen=True)
class WebPage:
    id: str
    title: str
    url: str
    excerpt: str


@dataclass(frozen=True)
class WebSearch:
    status: SearchStatus
    pages: tuple[WebPage, ...] = ()
    unverified_links: tuple[str, ...] = ()


def merge_searches(first: WebSearch, second: WebSearch) -> WebSearch:
    # Interleave the rankings so a useful second query doesn't get crowded out by the first.
    pages = {}
    for pair in zip_longest(first.pages, second.pages):
        for page in pair:
            if page is not None:
                pages.setdefault(page.id, page)
    if pages:
        return WebSearch("ok", tuple(pages.values())[:PAGE_LIMIT])

    links = tuple(dict.fromkeys(first.unverified_links + second.unverified_links))[:PAGE_LIMIT]
    if links:
        return WebSearch("unreadable", unverified_links=links)
    for status in ("unreadable", "empty", "unavailable", "unconfigured"):
        if first.status == status:
            return first
        if second.status == status:
            return second
    return first


def public_page_url(value: str) -> httpx.URL:
    url = httpx.URL(value)
    if (
        len(value) > 2_048 or url.scheme not in {"http", "https"} or not url.host
        or url.userinfo or url.port is not None
    ):
        raise ValueError("Expected a public web URL on a standard port.")
    return url.copy_with(fragment=None)


def unverified_result_links(urls: list[str]) -> tuple[str, ...]:
    links = []
    for value in urls:
        try:
            url = public_page_url(value)
        except (ValueError, httpx.InvalidURL):
            continue
        # Fallback links go to the browser only. Exclude literal IPs and local-style hostnames.
        host = url.raw_host.decode("ascii").rstrip(".")
        if re.fullmatch(r"(?:[a-z0-9-]+\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]+)", host) and not host.endswith(
            (".localhost", ".local", ".internal", ".home", ".lan")
        ):
            links.append(str(url))
    return tuple(dict.fromkeys(links))


class PublicPageTransport(PublicModelTransport):
    validate_url = staticmethod(public_page_url)

    def __init__(self, *, resolver: httpx.AsyncClient | None = None, limits: httpx.Limits = httpx.Limits()):
        super().__init__(limits=limits)
        self.resolver = resolver

    async def resolve(self, url: httpx.URL) -> list[str]:
        host = url.raw_host.decode("ascii").rstrip(".")
        try:
            return [str(ipaddress.ip_address(host))]
        except ValueError:
            pass
        if self.resolver is None:
            return await super().resolve(url)
        if not unverified_result_links([str(url)]):
            return []
        answers = await asyncio.gather(*(self.resolve_type(host, kind) for kind in (1, 28)))
        return [ip for record_set in answers for ip in record_set]

    async def resolve_type(self, host: str, kind: int) -> list[str]:
        # Connect to the resolver by its public IP and authenticate its DNS hostname with TLS.
        response = await self.resolver.get(
            "https://8.8.8.8/resolve",
            params={"name": host, "type": kind, "edns_client_subnet": "0.0.0.0/0"},
            headers={"Host": "dns.google", "Accept": "application/dns-json"},
            extensions={"sni_hostname": "dns.google"},
        )
        response.raise_for_status()
        data = response.json()
        if data.get("Status") != 0:
            return []
        return [str(ipaddress.ip_address(item["data"])) for item in data.get("Answer", [])
                if item["type"] == kind]


class PageText(HTMLParser):
    OMIT = frozenset({"script", "style", "noscript", "svg", "template", "nav", "footer"})
    BREAK = frozenset({"article", "section", "main", "div", "p", "br", "li", "tr", "h1", "h2", "h3"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skipped: list[str] = []
        self.parts: list[str] = []
        self.title: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.OMIT:
            self.skipped.append(tag)
        elif tag == "title":
            self.in_title = True
        elif tag in self.BREAK and not self.skipped:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.skipped and self.skipped[-1] == tag:
            self.skipped.pop()
        elif tag == "title":
            self.in_title = False
        elif tag in self.BREAK and not self.skipped:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipped:
            (self.title if self.in_title else self.parts).append(data)


async def read_bounded(response: httpx.Response) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=16_384):
        if len(body) + len(chunk) > MAX_PAGE_BYTES:
            raise ValueError("Response exceeds the size limit.")
        body.extend(chunk)
    return bytes(body)


def yandex_urls(body: bytes) -> list[str]:
    raw = json.loads(body)["rawData"]
    xml = base64.b64decode(raw, validate=True).decode("utf-8-sig")
    if "<!ENTITY" in xml:
        raise ValueError("Unexpected XML entity declaration.")
    root = ElementTree.fromstring(xml)
    if root.tag != "yandexsearch" or root.find("response") is None:
        raise ValueError("Unexpected Yandex search response.")
    error = root.find("./response/error")
    if error is not None:
        if error.get("code") == "15":
            return []
        raise ValueError("Yandex returned a search error.")
    urls = (node.findtext("url", "").strip() for node in root.findall(".//response//doc"))
    return [url for url in urls if url]


def tavily_urls(body: bytes) -> list[str]:
    results = json.loads(body)["results"]
    if not isinstance(results, list):
        raise TypeError("Unexpected Tavily search response.")
    if any(not isinstance(item, dict) or not isinstance(item.get("url"), str) for item in results):
        raise TypeError("Unexpected Tavily search result.")
    return [item["url"].strip() for item in results if item["url"].strip()]


def searxng_results(body: bytes) -> tuple[list[str], bool]:
    data = json.loads(body)
    results = data["results"]
    if not isinstance(results, list):
        raise TypeError("Unexpected SearXNG search response.")
    urls = []
    for item in results:
        value = item.get("url") if isinstance(item, dict) else None
        if not isinstance(value, str) or not value.strip():
            continue
        try:
            url = public_page_url(value.strip())
        except (ValueError, httpx.InvalidURL):
            continue
        # Yandex can include a generated answer with a synthetic URL in its web results.
        if url.host in {"yandex.ru", "yandex.com"} and url.path.startswith("/genanswer_fake_"):
            continue
        urls.append(str(url))
    upstream_failed = bool(data.get("unresponsive_engines"))
    if not urls and (results or upstream_failed):
        raise ValueError("SearXNG returned no usable search results.")
    return urls, upstream_failed


def relevant_excerpt(lines: list[str], query: str) -> str:
    words = set(re.findall(r"[^\W\d_]{4,}", query.casefold()))
    chunks = [line[start:start + 800] for line in lines for start in range(0, len(line), 800)]
    def score(line: str) -> int:
        text = line.casefold()
        return sum(word in text for word in words)

    scores = [score(chunk) for chunk in chunks]
    ranked = sorted(range(len(chunks)), key=lambda index: -(
        scores[index] * 2 + max(scores[max(0, index - 1):index + 2])
    ))
    selected = []
    available = MAX_EXCERPT
    for index in ranked:
        if available < 120:
            break
        text = chunks[index][:available - 1]
        selected.append((index, text))
        available -= len(text) + 1
    return "\n".join(text for _, text in sorted(selected))


async def read_candidate(client: httpx.AsyncClient, value: str, query: str) -> WebPage | None:
    try:
        async with asyncio.timeout(7):
            url = public_page_url(value)
            for attempt in range(3):
                async with client.stream("GET", url) as response:
                    if response.status_code in REDIRECTS and attempt < 2:
                        location = response.headers.get("location")
                        if not location:
                            return None
                        target = public_page_url(str(url.join(location)))
                        if url.scheme == "https" and target.scheme != "https":
                            return None
                        url = target
                        continue
                    response.raise_for_status()
                    media = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if media not in {"text/html", "application/xhtml+xml", "text/plain"}:
                        return None
                    data = (await read_bounded(response)).decode(response.encoding or "utf-8", errors="replace")
                    break

            title = url.host
            if media != "text/plain":
                parser = PageText()
                parser.feed(data)
                parser.close()
                title = " ".join(" ".join(parser.title).split()) or title
                data = "".join(parser.parts)
            if title.casefold().strip(" ?!.") in {"вы не робот", "проверка браузера", "just a moment", "attention required"}:
                return None
            lines = list(dict.fromkeys(" ".join(line.split()) for line in data.splitlines() if line.strip()))
            excerpt = relevant_excerpt(lines, query)
            if not excerpt:
                return None
            address = str(url)
            return WebPage(sha256(address.encode()).hexdigest()[:32], title[:400], address, excerpt)
    except (TimeoutError, httpx.HTTPError, httpx.InvalidURL, OSError, LookupError, ValueError, TypeError):
        return None


async def search_web(query: str, settings: AISettings) -> WebSearch:
    provider = settings.web_search_provider
    upstream_failed = False
    if provider == "searxng":
        if not settings.searxng_base_url.strip():
            return WebSearch("unconfigured")
        try:
            base_url = httpx.URL(settings.searxng_base_url)
        except httpx.InvalidURL:
            return WebSearch("unconfigured")
        if base_url.scheme not in {"http", "https"} or not base_url.host or base_url.userinfo or base_url.query or base_url.fragment:
            return WebSearch("unconfigured")
        endpoint = str(base_url).rstrip("/") + "/search"
        request = {"data": {"q": query, "format": "json", "language": "ru-RU", "categories": "general"}}
    elif provider == "tavily":
        if not settings.tavily_api_key:
            return WebSearch("unconfigured")
        endpoint = TAVILY_URL
        body = {
            "query": query,
            "search_depth": "basic",
            "max_results": CANDIDATE_LIMIT,
            "auto_parameters": False,
            "include_answer": False,
            "include_raw_content": False,
        }
        request = {"headers": {"Authorization": f"Bearer {settings.tavily_api_key}"}, "json": body}
    else:
        if not settings.yandex_search_api_key or not settings.yandex_search_folder_id:
            return WebSearch("unconfigured")
        endpoint = YANDEX_URL
        body = {
            "query": {"queryText": query, "searchType": "SEARCH_TYPE_RU", "page": "0"},
            "groupSpec": {"groupMode": "GROUP_MODE_FLAT", "groupsOnPage": str(CANDIDATE_LIMIT)},
            "responseFormat": "FORMAT_XML",
            "folderId": settings.yandex_search_folder_id,
        }
        request = {"headers": {"Authorization": f"Api-Key {settings.yandex_search_api_key}"}, "json": body}
    try:
        async with (
            asyncio.timeout(9 if provider == "searxng" else 5),
            httpx.AsyncClient(trust_env=False, timeout=9 if provider == "searxng" else 5) as api,
            api.stream("POST", endpoint, **request) as response,
        ):
            response.raise_for_status()
            payload = await read_bounded(response)
            if provider == "searxng":
                candidates, upstream_failed = searxng_results(payload)
            elif provider == "tavily":
                candidates = tavily_urls(payload)
            else:
                candidates = yandex_urls(payload)
            urls = list(dict.fromkeys(candidates))[:CANDIDATE_LIMIT]
    except (TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError, ElementTree.ParseError):
        return WebSearch("unavailable")

    if not urls:
        return WebSearch("empty")
    # Numeric destinations can be shared across hostnames. Each connection needs its own TLS identity.
    async with httpx.AsyncClient(trust_env=False, timeout=3) as dns_client:
        transport = PublicPageTransport(
            resolver=dns_client if settings.web_page_dns == "google" else None,
            limits=httpx.Limits(max_keepalive_connections=0),
        )
        async with httpx.AsyncClient(transport=transport, trust_env=False) as reader:
            results = await asyncio.gather(*(read_candidate(reader, url, query) for url in urls))
    pages = tuple({page.id: page for page in results if page is not None}.values())[:PAGE_LIMIT]
    if not pages:
        return WebSearch("unreadable", unverified_links=unverified_result_links(urls)[:PAGE_LIMIT])
    return WebSearch("partial" if upstream_failed or None in results else "ok", pages)
