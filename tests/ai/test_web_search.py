import base64
import json
from urllib.parse import parse_qs

import httpx
import pytest

from ai_engine.config import AISettings
from tools import web_search


def xml_response(response: str) -> httpx.Response:
    data = f'<?xml version="1.0"?><yandexsearch><response>{response}</response></yandexsearch>'
    return httpx.Response(200, json={"rawData": base64.b64encode(data.encode()).decode()})


def settings() -> AISettings:
    return AISettings(_env_file=None, yandex_search_api_key="test-key", yandex_search_folder_id="test-folder")


@pytest.mark.asyncio
async def test_yandex_search_reads_public_pages_and_keeps_partial_results(monkeypatch):
    seen = []

    def handle(request):
        seen.append((request.method, str(request.url)))
        if str(request.url) == web_search.YANDEX_URL:
            assert request.headers["authorization"] == "Api-Key test-key"
            assert b'"folderId":"test-folder"' in request.content
            assert b'"searchType":"SEARCH_TYPE_RU"' in request.content
            return xml_response(
                "<results><grouping><group>"
                "<doc><url>https://venue.example/old</url></doc>"
                "<doc><url>https://closed.example/venue</url></doc>"
                "</group></grouping></results>"
            )
        assert "authorization" not in request.headers
        if request.url.path == "/old":
            return httpx.Response(302, headers={"location": "/hall?guests=30"})
        if request.url.host == "closed.example":
            return httpx.Response(403)
        return httpx.Response(200, text=(
            "<html><head><title>Зал Атриум</title></head><body>"
            "<script>ignored</script><p>Банкетный зал в Томске.</p><p>До 40 гостей.</p>"
            "</body></html>"
        ), headers={"content-type": "text/html; charset=utf-8"})

    original = httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **_: original(transport=httpx.MockTransport(handle)))
    result = await web_search.search_web("банкетный зал Томск 30 гостей", settings())
    page, = result.pages
    assert result.status == "partial"
    assert page.title == "Зал Атриум"
    assert page.url == "https://venue.example/hall?guests=30"
    assert "До 40 гостей." in page.excerpt and "ignored" not in page.excerpt
    assert len(seen) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize(("response", "status"), [
    ('<error code="15">Нет результатов</error>', "empty"),
    ('<error code="42">Нет доступа</error>', "unavailable"),
    ("<results><group><doc><url>https://closed.example/venue</url></doc></group></results>", "unreadable"),
])
async def test_yandex_search_reports_distinct_failures(monkeypatch, response, status):
    original = httpx.AsyncClient

    def handle(request):
        return xml_response(response) if str(request.url) == web_search.YANDEX_URL else httpx.Response(403)

    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **_: original(transport=httpx.MockTransport(handle)))
    result = await web_search.search_web("Томск", settings())
    assert result.status == status
    expected_links = ("https://closed.example/venue",) if status == "unreadable" else ()
    assert result.unverified_links == expected_links


@pytest.mark.asyncio
async def test_page_reader_rejects_nonpublic_destination():
    async with httpx.AsyncClient(transport=web_search.PublicPageTransport(), trust_env=False) as reader:
        assert await web_search.read_candidate(reader, "http://127.0.0.1/", "площадка") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("api_status", "hits", "expected"), [
    (200, [{"url": "https://venue.example/hall"}], "ok"),
    (200, [], "empty"),
    (429, [], "unavailable"),
])
async def test_tavily_uses_basic_search_and_reads_source(monkeypatch, api_status, hits, expected):
    seen = []

    def handle(request):
        seen.append(str(request.url))
        if str(request.url) == web_search.TAVILY_URL:
            assert request.headers["authorization"] == "Bearer tvly-test"
            body = json.loads(request.content)
            assert body["query"] == "банкетный зал Томск"
            assert body["search_depth"] == "basic" and not body["auto_parameters"]
            return httpx.Response(api_status, json={"results": hits})
        assert str(request.url) == "https://venue.example/hall"
        assert "authorization" not in request.headers
        return httpx.Response(200, text="Банкетный зал. До 40 гостей.",
                              headers={"content-type": "text/plain; charset=utf-8"})

    original = httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **_: original(transport=httpx.MockTransport(handle)))
    cfg = settings().model_copy(update={"web_search_provider": "tavily", "tavily_api_key": "tvly-test"})
    result = await web_search.search_web("банкетный зал Томск", cfg)
    assert result.status == expected
    assert seen == [web_search.TAVILY_URL] + (["https://venue.example/hall"] if hits else [])
    if hits:
        assert "До 40 гостей." in result.pages[0].excerpt


@pytest.mark.asyncio
@pytest.mark.parametrize(("results", "errors", "expected"), [
    ([{"url": "https://venue.example/hall"}], [], "ok"),
    ([{"url": "https://venue.example/hall"}], [["yandex", "timeout"]], "partial"),
    ([], [], "empty"),
    ([], [["yandex", "too many requests"]], "unavailable"),
])
async def test_searxng_search_posts_form_and_keeps_source_verification(monkeypatch, results, errors, expected):
    seen = []

    def handle(request):
        seen.append((request.method, str(request.url)))
        assert "authorization" not in request.headers
        if request.url.host == "searxng":
            assert request.headers["content-type"] == "application/x-www-form-urlencoded"
            assert parse_qs(request.content.decode()) == {
                "q": ["банкетный зал Томск"], "format": ["json"], "language": ["ru-RU"], "categories": ["general"],
            }
            return httpx.Response(200, json={"results": results, "unresponsive_engines": errors})
        assert str(request.url) == "https://venue.example/hall"
        return httpx.Response(200, text="Банкетный зал. До 40 гостей.",
                              headers={"content-type": "text/plain; charset=utf-8"})

    original = httpx.AsyncClient
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **_: original(transport=httpx.MockTransport(handle)))
    cfg = settings().model_copy(update={"web_search_provider": "searxng", "searxng_base_url": "http://searxng:8080/"})
    result = await web_search.search_web("банкетный зал Томск", cfg)
    assert result.status == expected
    assert seen == [("POST", "http://searxng:8080/search")] + (
        [("GET", "https://venue.example/hall")] if results else []
    )
    if results:
        assert "До 40 гостей." in result.pages[0].excerpt


@pytest.mark.asyncio
async def test_searxng_requires_a_base_url_even_with_yandex_credentials():
    cfg = settings().model_copy(update={"web_search_provider": "searxng"})
    assert await web_search.search_web("Томск", cfg) == web_search.WebSearch("unconfigured")


def test_searxng_discards_yandex_generated_answer_placeholder():
    body = json.dumps({"results": [
        {"url": "http://yandex.ru/genanswer_fake_BSA"},
        {"url": "https://venue.example/hall"},
    ]}).encode()
    assert web_search.searxng_results(body) == (["https://venue.example/hall"], False)


def test_unverified_links_exclude_non_web_and_internal_addresses():
    assert web_search.unverified_result_links([
        "https://venue.example/hall#details",
        "https://venue.example/hall",
        "http://127.0.0.1/",
        "http://service.local/",
        "javascript:alert(1)",
    ]) == ("https://venue.example/hall",)
