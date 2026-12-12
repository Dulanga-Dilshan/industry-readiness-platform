"""Resolve a company logo through Wikidata, search, and LinkedIn fallbacks."""
import asyncio
import json
import re
import unicodedata
from urllib.parse import quote, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup
from ddgs import DDGS

from .logo_http import MAX_IMAGE, fetch, host_matches, logo_session, safe_host
from .logo_image import valid_image

RESOLVER_VERSION = "verified-company-2"
SKIP_DOMAINS = {
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com",
    "wikipedia.org", "crunchbase.com", "glassdoor.com", "zoominfo.com",
    "dnb.com", "pitchbook.com", "github.com", "youtube.com", "google.com",
    "medium.com", "reddit.com", "quora.com", "bloomberg.com",
    "grokipedia.com", "wikidata.org", "indeed.com", "ambitionbox.com",
    "g2.com", "capterra.com", "trustpilot.com", "owler.com",
}
LEGAL_SUFFIXES = {"pvt", "private", "ltd", "limited", "inc", "llc", "corp", "corporation", "plc", "gmbh", "co"}


class AmbiguousCompany(Exception):
    """Multiple plausible domains were identified for one name."""


def company_identity(name):
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", name).casefold())
    while words and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return "".join(words)


def _site_host(url):
    host = safe_host(url)
    return host.removeprefix("www.") if host else None


def _domain_matches_company(domain, company_name):
    labels = domain.removeprefix("www.").split(".")
    if len(labels) in (2, 3):
        if len(labels) == 3 and labels[1] not in {"co", "com", "org", "net"}:
            return False
        return bool(company_name and company_identity(labels[0]) == company_identity(company_name))
    return False


def _build_hunter_url(domain):
    return f"https://logos.hunter.io/{quote(domain, safe='')}"


def _build_favicon_url(domain):
    return "https://www.google.com/s2/favicons?" + urlencode({"domain": domain, "sz": 128})


async def _image(session, url, allowed):
    response = await fetch(session, url, limit=MAX_IMAGE, allowed=allowed)
    if response and valid_image(response[0]):
        return response[1]
    return None


def _object(value):
    return value if isinstance(value, dict) else {}


def _array(value):
    return value if isinstance(value, list) else []


async def _json(session, url, params=None):
    response = await fetch(session, url, params=params, allowed=lambda h: h == "www.wikidata.org")
    if response:
        try:
            return _object(json.loads(response[0]))
        except (ValueError, UnicodeError):
            pass
    return {}


def _official_domains(entity, company_name):
    identity = company_identity(company_name)
    names = [_object(label).get("value") for label in _object(entity.get("labels")).values()]
    names.extend(_object(alias).get("value") for aliases in _object(entity.get("aliases")).values()
                 for alias in _array(aliases))
    if not identity or not any(isinstance(name, str) and company_identity(name) == identity for name in names):
        return set()
    claims = _array(_object(entity.get("claims")).get("P856"))
    ranked = []
    for claim in map(_object, claims):
        if claim.get("rank") == "deprecated" or "P582" in _object(claim.get("qualifiers")):
            continue
        website = _object(_object(claim.get("mainsnak")).get("datavalue")).get("value")
        host = _site_host(website)
        if host and not any(host_matches(host, bad) for bad in SKIP_DOMAINS):
            ranked.append((claim.get("rank") == "preferred", host))
    return {host for preferred, host in ranked if preferred or not any(rank for rank, _ in ranked)}


async def _domain_from_wikidata(session, company_name):
    data = await _json(session, "https://www.wikidata.org/w/api.php", {
        "action": "wbsearchentities", "search": company_name, "language": "en", "format": "json", "limit": 3,
    })
    domains = set()
    for item in _array(data.get("search"))[:3]:
        entity_id = _object(item).get("id")
        if not isinstance(entity_id, str) or not re.fullmatch(r"Q[1-9][0-9]*", entity_id):
            continue
        result = await _json(session, f"https://www.wikidata.org/wiki/Special:EntityData/{entity_id}.json")
        entity = _object(_object(result.get("entities")).get(entity_id))
        domains.update(_official_domains(entity, company_name))
        if len(domains) > 1:
            raise AmbiguousCompany
    return next(iter(domains), None)


def _organizations(soup):
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except (TypeError, ValueError):
            continue
        for item in data if isinstance(data, list) else [data]:
            for node in _array(_object(item).get("@graph")) or [item]:
                node = _object(node)
                kind = node.get("@type")
                kinds = [kind] if isinstance(kind, str) else _array(kind)
                if any(t in {"Organization", "Corporation", "LocalBusiness"} for t in kinds if isinstance(t, str)):
                    yield node


def _meta(soup, name):
    tag = soup.find("meta", property=name) or soup.find("meta", attrs={"name": name})
    return tag.get("content", "") if tag else ""


def _organization_matches(node, name):
    value = node.get("name")
    return isinstance(value, str) and bool(company_identity(name)) and company_identity(value) == company_identity(name)


async def _verified_site(session, domain, name):
    response = await fetch(session, f"https://{domain}/", allowed=lambda h: h.removeprefix("www.") == domain)
    if not response:
        return None
    soup = BeautifulSoup(response[0], "html.parser")
    label = _meta(soup, "og:site_name")
    if (label and company_identity(label) == company_identity(name)) or any(
        _organization_matches(node, name) for node in _organizations(soup)
    ):
        return soup, response[1]
    return None


async def _search(query, sem):
    def blocking():
        try:
            with DDGS(timeout=3) as ddgs:
                return list(ddgs.text(query, max_results=6, backend="html"))
        except Exception:
            return []
    async with sem:
        return await asyncio.to_thread(blocking)


async def _domain_from_search(session, name, sem):
    results = await _search(f"{name} official website", sem)
    candidates = sorted({host for row in results if (host := _site_host(_object(row).get("href")))
                         and _domain_matches_company(host, name)
                         and not any(host_matches(host, bad) for bad in SKIP_DOMAINS)})
    verified = []
    for domain in candidates[:3]:
        site = await _verified_site(session, domain, name)
        if site:
            verified.append((domain, site))
        if len(verified) > 1:
            raise AmbiguousCompany
    return verified[0] if len(verified) == 1 else None


async def _linkedin_stage(session, name, sem):
    results = await _search(f"{name} site:linkedin.com/company", sem)
    verified = set()
    for row in results[:4]:
        href = _object(row).get("href")
        if not host_matches(safe_host(href), "linkedin.com"):
            continue
        slug = re.fullmatch(r"/company/([\w-]+)/?", urlsplit(href).path, re.ASCII)
        if not slug or company_identity(slug[1]) != company_identity(name):
            continue
        page = f"https://www.linkedin.com/company/{slug[1]}/"
        response = await fetch(session, page, allowed=lambda h: h == "www.linkedin.com")
        if not response:
            continue
        soup = BeautifulSoup(response[0], "html.parser")
        nodes = [node for node in _organizations(soup) if _organization_matches(node, name)]
        page_name = _meta(soup, "og:title").split("|", 1)[0].strip()
        if not nodes and company_identity(page_name) != company_identity(name):
            continue
        urls = [node.get("logo") for node in nodes]
        urls.extend([_meta(soup, "og:image"), _meta(soup, "twitter:image")])
        for candidate in urls:
            if isinstance(candidate, dict):
                candidate = candidate.get("url") or candidate.get("contentUrl")
            if not isinstance(candidate, str) or not candidate:
                continue
            url = urljoin(response[1], candidate)
            if host_matches(safe_host(url), "licdn.com"):
                if logo := await _image(session, url, lambda h: host_matches(h, "licdn.com")):
                    verified.add(logo)
                    break
    return next(iter(verified)) if len(verified) == 1 else None


async def _domain_logo(session, domain, site):
    soup, page_url = site
    for icon in soup.find_all("link", rel=lambda value: value and "icon" in value, href=True, limit=3):
        url = urljoin(page_url, icon["href"])
        if logo := await _image(session, url, lambda h: h.removeprefix("www.") == domain):
            return logo, "website"
    if logo := await _image(session, _build_hunter_url(domain), lambda h: h == "logos.hunter.io"):
        return logo, "hunter"
    if logo := await _image(session, _build_favicon_url(domain), lambda h: h in {"www.google.com", "t0.gstatic.com",
                             "t1.gstatic.com", "t2.gstatic.com", "t3.gstatic.com", "encrypted-tbn0.gstatic.com"}):
        return logo, "favicon"
    return None, None


async def get_company_logo(session, company_name, sem):
    result = {"name": company_name, "logo": None, "source": "none", "domain": None}
    if len(company_identity(company_name)) < 2:
        return result

    async def resolve():
        domain = await _domain_from_wikidata(session, company_name)
        if domain and (site := await _verified_site(session, domain, company_name)):
            logo, source = await _domain_logo(session, domain, site)
            if logo:
                return {**result, "logo": logo, "source": source, "domain": domain}
        found = await _domain_from_search(session, company_name, sem)
        if found:
            domain, site = found
            logo, source = await _domain_logo(session, domain, site)
            if logo:
                return {**result, "logo": logo, "source": source, "domain": domain}
        logo = await _linkedin_stage(session, company_name, sem)
        return {**result, "logo": logo, "source": "linkedin"} if logo else result

    try:
        return await asyncio.wait_for(resolve(), timeout=12)
    except (asyncio.TimeoutError, AmbiguousCompany):
        return result


async def get_company_logos(names, concurrency=8):
    sem = asyncio.Semaphore(concurrency)

    async def resolve(session, name):
        # Network connections are bounded by the connector; keep no more than
        # concurrency active companies in this utility too.
        async with companies:
            try:
                return await get_company_logo(session, name, sem)
            except Exception:
                return {"name": name, "logo": None, "source": "none", "domain": None}

    companies = asyncio.Semaphore(concurrency)
    async with logo_session(concurrency) as session:
        return await asyncio.gather(*(resolve(session, name) for name in names))
