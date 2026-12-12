import asyncio
import socket
import struct
import zlib
from collections import OrderedDict

import pytest

from scraper import logo_pipeline as pipeline, logos
from scraper.logo_http import PublicResolver, fetch, safe_host
from scraper.logo_image import valid_image


@pytest.mark.parametrize("value", [
    "https://127.0.0.1/logo", "https://169.254.1.1/logo", "https://[::1]/logo",
    "https://[::ffff:10.0.0.4]/logo", "https://[64:ff9b::a00:1]/logo",
    "https://user:pass@company.example/logo", "https://company.example:8080/logo",
    "file:///var/logo", "https://company.example\\invalid/logo",
])
def test_unusable_destinations_are_rejected(value):
    assert safe_host(value) is None


def test_public_resolver_hands_the_connector_only_checked_numeric_addresses(monkeypatch):
    async def run():
        loop = asyncio.get_running_loop()
        requests = []

        async def dns(host, port, **kwargs):
            requests.append((host, port))
            destination = "93.184.216.34" if len(requests) == 1 else "10.0.0.12"
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (destination, port))]

        monkeypatch.setattr(loop, "getaddrinfo", dns)
        resolver = PublicResolver()
        rows = await resolver.resolve("example.com", 443)
        assert rows[0]["host"] == "93.184.216.34" and rows[0]["flags"] == socket.AI_NUMERICHOST
        assert requests == [("example.com", 443)]
        with pytest.raises(OSError, match="nonpublic"):
            await resolver.resolve("example.com", 443)

    asyncio.run(run())


class Response:
    def __init__(self, status, headers=None, chunks=()):
        self.status = status
        self.headers = headers or {}
        self.content_length = None
        self.chunks = chunks
        self.content = self
        self.url = ""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def iter_chunked(self, _size):
        for item in self.chunks:
            yield item


class FakeHTTP:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requested = []

    def get(self, url, **kwargs):
        assert not kwargs["allow_redirects"]
        self.requested.append(url)
        response = next(self.responses)
        response.url = url
        return response


def test_fetch_resolves_relative_redirect_revalidates_destination_and_limits_body():
    session = FakeHTTP([Response(302, {"Location": "/asset.png"}), Response(200, chunks=[b"test"])])
    assert asyncio.run(fetch(session, "https://company.example/logo")) == (b"test", "https://company.example/asset.png")
    unsafe = FakeHTTP([Response(302, {"Location": "https://[::1]/private"})])
    assert asyncio.run(fetch(unsafe, "https://company.example/logo")) is None and len(unsafe.requested) == 1
    downgrade = FakeHTTP([Response(302, {"Location": "http://company.example/asset"})])
    assert asyncio.run(fetch(downgrade, "HTTPS://company.example/logo")) is None and len(downgrade.requested) == 1
    oversized = FakeHTTP([Response(200, chunks=[b"123", b"456"])])
    assert asyncio.run(fetch(oversized, "https://company.example/logo", limit=5)) is None


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _png(width=32):
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, 32, 8, 2, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress((b"\x00" + b"\x00\x80\xff" * width) * 32)) + _chunk(b"IEND", b""))


def test_image_validation_checks_bytes_structure_and_dimensions():
    image = _png()
    assert valid_image(image)
    assert not valid_image(b"<svg onload='not executed'>")
    assert not valid_image(image[:-1])
    assert not valid_image(image[:-1] + bytes([image[-1] ^ 1]))
    assert not valid_image(_png(2))


def test_wikidata_claim_lists_and_identity_verification():
    def claim(url, rank="normal"):
        return {"rank": rank, "mainsnak": {"datavalue": {"value": url}}}

    entity = {"labels": {"en": {"value": "Acme Limited"}}, "claims": {"P856": [
        {}, claim("https://fake.example", "deprecated"), claim("https://old.example"),
        claim("https://www.acme.example/", "preferred"), claim("https://[::1]", "preferred"),
    ]}}
    assert pipeline._official_domains(entity, "ACME Ltd.") == {"acme.example"}
    assert pipeline._official_domains(entity, "Acme Engineering") == set()
    assert pipeline._official_domains({"claims": {"P856": "bad"}}, "Acme") == set()
    assert not pipeline._domain_matches_company("acme-billing.example", "Acme")
    assert pipeline._domain_matches_company("www.acme.co.uk", "Acme Ltd")
    assert not pipeline.host_matches("licdn.com.other.example", "licdn.com")
    assert pipeline._build_favicon_url("acme.example") == "https://www.google.com/s2/favicons?domain=acme.example&sz=128"


def test_wikidata_ignores_first_unrelated_result_and_validates_image(monkeypatch):
    async def data(session, url, params=None):
        if params:
            return {"search": [{"id": "Q1"}, {"id": "Q2"}]}
        item, name, domain = ("Q1", "Acme Studio", "studio.example") if "Q1" in url else ("Q2", "Acme", "acme.example")
        return {"entities": {item: {"labels": {"en": {"value": name}}, "claims": {"P856": [
            {"mainsnak": {"datavalue": {"value": f"https://{domain}"}}}
        ]}}}}

    async def website(session, url, **kwargs):
        if url == "https://acme.example/":
            return b'<meta property="og:site_name" content="Acme"><link rel="icon" href="/mark.png">', url
        if url == "https://acme.example/mark.png":
            return _png(), url
        return None

    monkeypatch.setattr(pipeline, "_json", data)
    monkeypatch.setattr(pipeline, "fetch", website)
    result = asyncio.run(pipeline.get_company_logo(None, "Acme", asyncio.Semaphore(1)))
    assert result == {"name": "Acme", "logo": "https://acme.example/mark.png",
                      "source": "website", "domain": "acme.example"}


def test_ambiguous_verified_search_prefers_no_logo(monkeypatch):
    async def search(*args):
        return [{"href": "https://irrelevant.example"}, {"href": "https://acme.com"}, {"href": "https://acme.org"}]

    async def verified(session, domain, name):
        return (None, f"https://{domain}")

    async def wikidata(*args):
        return None

    monkeypatch.setattr(pipeline, "_search", search)
    monkeypatch.setattr(pipeline, "_verified_site", verified)
    monkeypatch.setattr(pipeline, "_domain_from_wikidata", wikidata)
    result = asyncio.run(pipeline.get_company_logo(None, "Acme", asyncio.Semaphore(1)))
    assert result["logo"] is None


def test_logo_cache_expiration_and_limit(monkeypatch):
    calls, now = [], [0]

    async def fake(session, company, sem):
        calls.append(company)
        return {"logo": None}

    monkeypatch.setattr(logos, "_cache", OrderedDict())
    monkeypatch.setattr(logos, "monotonic", lambda: now[0])
    monkeypatch.setattr(logos, "CACHE_MAX", 2)
    monkeypatch.setattr(logos, "get_company_logo", fake)
    asyncio.run(logos.find_logos(["Acme", "ACME", "Beta"]))
    assert calls == ["Acme", "Beta"] and len(logos._cache) == 2
    now[0] = logos.NEGATIVE_TTL + 1
    asyncio.run(logos.find_logos(["Acme", "Foxtrot"]))
    assert calls == ["Acme", "Beta", "Acme", "Foxtrot"] and len(logos._cache) == 2
