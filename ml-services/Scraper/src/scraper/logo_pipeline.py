# logo_pipeline.py
import asyncio
import json
import random
import re
from urllib.parse import urlparse

import aiohttp
from bs4 import BeautifulSoup
from ddgs import DDGS


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
]

HTML_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

LINKEDIN_COMPANY_RE = re.compile(
    r"^https?://([a-z]{2,3}\.)?linkedin\.com/company/([^/?#]+)", re.I
)

SKIP_DOMAINS = {
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com",
    "wikipedia.org", "crunchbase.com", "glassdoor.com", "zoominfo.com",
    "dnb.com", "pitchbook.com", "github.com", "youtube.com", "google.com",
    "medium.com", "reddit.com", "quora.com", "bloomberg.com",
    "grokipedia.com", "wikidata.org", "indeed.com", "ambitionbox.com",
    "g2.com", "capterra.com", "trustpilot.com", "owler.com",
}

LEGAL_SUFFIX_RE = re.compile(
    r"\b(pvt|private|ltd|limited|inc|llc|corp|corporation|plc|gmbh|co)\b\.?",
    re.I,
)


def _clean_name(name: str) -> str:
    name = LEGAL_SUFFIX_RE.sub("", name)
    return re.sub(r"\s+", " ", name).strip(" ,.-")


def _normalise(s: str) -> str:
    """Lowercase, alphanumeric only — for fuzzy matching."""
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _domain_matches_company(domain: str, company_name: str) -> bool:
    """
    True if the domain plausibly belongs to the company.
    Handles cases like:
      - "rootcode" → rootcode.ai  ✓
      - "virtusa" → virtusa.com   ✓
      - "wso2" → wso2.com         ✓
      - "atlassian" → grokipedia.com  ✗
      - "CreativeX Technology" → creativexlab.online  ✓ (slug contains 'creativex')
      - "99x" → 99x.io            ✓
    """
    d = _normalise(domain.split(".")[0])  # strip TLD; also handles subdomains
    c = _normalise(_clean_name(company_name))
    if not d or not c:
        return False
    # Exact / substring match either way
    if c in d or d in c:
        return True
    # First token of multi-word name (e.g. "creativex technology" → "creativex")
    first_token = _normalise(_clean_name(company_name).split()[0])
    if len(first_token) >= 4 and first_token in d:
        return True
    return False


def _build_hunter_url(domain: str) -> str:
    return f"https://logos.hunter.io/{domain}"


def _build_favicon_url(domain: str) -> str:
    return f"https://www.google.com/s2/favicons?domain={domain}&sz=128"


async def _url_is_image(
    session: aiohttp.ClientSession, url: str, timeout: float = 6.0
) -> bool:
    try:
        async with session.head(
            url,
            timeout=aiohttp.ClientTimeout(total=timeout),
            allow_redirects=True,
        ) as r:
            if r.status != 200:
                return False
            cl = int(r.headers.get("Content-Length", 0) or 0)
            ctype = r.headers.get("Content-Type", "")
            return ("image" in ctype) and cl > 500
    except Exception:
        return False


# ─── Stage 1: Wikidata ──────────────────────────────────────────────────────
async def _domain_from_wikidata(
    session: aiohttp.ClientSession, company_name: str, timeout: float = 10.0
) -> str | None:
    search_url = "https://www.wikidata.org/w/api.php"
    params = {
        "action": "wbsearchentities",
        "search": company_name,
        "language": "en",
        "format": "json",
        "limit": 3,
    }
    headers = {"User-Agent": "LogoFetcherBot/1.0"}
    try:
        async with session.get(
            search_url, params=params, headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as r:
            data = await r.json(content_type=None)
    except Exception:
        return None

    for item in data.get("search", []):
        entity_id = item.get("id")
        if not entity_id:
            continue
        entity_url = f"https://www.wikidata.org/wiki/Special:EntityData/{entity_id}.json"
        try:
            async with session.get(
                entity_url, headers=headers,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as r:
                ent = await r.json(content_type=None)
        except Exception:
            continue
        claims = ent.get("entities", {}).get(entity_id, {}).get("claims", {})
        if "P856" in claims:
            try:
                site = claims["P856"]["mainsnak"]["datavalue"]["value"]
            except (KeyError, TypeError):
                continue
            domain = urlparse(site).netloc.replace("www.", "")
            if domain:
                return domain
    return None


# ─── Stage 2: DDG search → validated domain ─────────────────────────────────
async def _domain_from_search(
    session: aiohttp.ClientSession, company_name: str, sem: asyncio.Semaphore
) -> str | None:
    clean = _clean_name(company_name)
    queries = [
        f"{clean} official website",
        f"{clean} software",
        clean,
    ]

    async def _one(query: str) -> str | None:
        def _blocking():
            try:
                with DDGS() as ddgs:
                    return list(ddgs.text(query, max_results=8, backend="html"))
            except Exception:
                return []
        async with sem:
            results = await asyncio.to_thread(_blocking)
        for r in results:
            href = r.get("href", "")
            domain = urlparse(href).netloc.lower().replace("www.", "")
            if not domain:
                continue
            if any(bad in domain for bad in SKIP_DOMAINS):
                continue
            # >>> KEY FIX: only accept domains that match the company name <<<
            if _domain_matches_company(domain, company_name):
                return domain
        return None

    tasks = [asyncio.create_task(_one(q)) for q in queries]
    try:
        for coro in asyncio.as_completed(tasks):
            try:
                res = await coro
            except Exception:
                res = None
            if res:
                for t in tasks:
                    t.cancel()
                return res
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
    return None


# ─── Stage 3: LinkedIn ──────────────────────────────────────────────────────
async def _linkedin_company_url(
    company_name: str, sem: asyncio.Semaphore
) -> str | None:
    clean = _clean_name(company_name)
    queries = [
        f"{clean} site:linkedin.com/company",
        f"{clean} linkedin",
        f"site:linkedin.com/company {clean}",
    ]

    async def _one(query: str) -> str | None:
        def _blocking():
            try:
                with DDGS() as ddgs:
                    return list(ddgs.text(query, max_results=6, backend="html"))
            except Exception:
                return []
        async with sem:
            results = await asyncio.to_thread(_blocking)
        for r in results:
            href = r.get("href", "")
            m = LINKEDIN_COMPANY_RE.match(href)
            if m:
                return f"https://www.linkedin.com/company/{m.group(2)}/"
        return None

    tasks = [asyncio.create_task(_one(q)) for q in queries]
    try:
        for coro in asyncio.as_completed(tasks):
            try:
                res = await coro
            except Exception:
                res = None
            if res:
                for t in tasks:
                    t.cancel()
                return res
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
    return None


async def _fetch_html(
    session: aiohttp.ClientSession, url: str, sem: asyncio.Semaphore,
    timeout: float = 15.0,
) -> str | None:
    headers = {**HTML_HEADERS, "User-Agent": random.choice(USER_AGENTS)}
    async with sem:
        try:
            async with session.get(
                url, headers=headers,
                timeout=aiohttp.ClientTimeout(total=timeout),
                allow_redirects=True,
            ) as r:
                if r.status in (403, 429, 999):
                    return None
                if r.status != 200:
                    return None
                return await r.text(errors="ignore")
        except Exception:
            return None


def _logo_from_jsonld(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except Exception:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            nodes = graph if isinstance(graph, list) else [item]
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                if node.get("@type") not in ("Organization", "Corporation"):
                    continue
                logo = node.get("logo")
                if isinstance(logo, dict):
                    logo = logo.get("url") or logo.get("contentUrl")
                if isinstance(logo, str) and "licdn.com" in logo:
                    return logo
    return None


def _logo_from_meta(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for prop in ("og:image", "twitter:image"):
        tag = soup.find("meta", attrs={"property": prop}) or soup.find(
            "meta", attrs={"name": prop}
        )
        if tag:
            u = tag.get("content", "")
            if "licdn.com" in u and "company-logo" in u:
                return u
    return None


def _domain_from_linkedin_html(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except Exception:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            nodes = graph if isinstance(graph, list) else [item]
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                if node.get("@type") in ("Organization", "Corporation"):
                    url = node.get("url")
                    if isinstance(url, str) and url.startswith("http"):
                        return urlparse(url).netloc.replace("www.", "")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.startswith("http") and "linkedin.com" not in href:
            domain = urlparse(href).netloc.replace("www.", "")
            if domain and "." in domain:
                return domain
    return None


async def _linkedin_stage(
    session: aiohttp.ClientSession,
    company_name: str,
    sem: asyncio.Semaphore,
) -> tuple[str | None, str | None]:
    page_url = await _linkedin_company_url(company_name, sem)
    if not page_url:
        return None, None

    html = await _fetch_html(session, page_url, sem)
    if not html:
        return None, None

    logo = _logo_from_jsonld(html) or _logo_from_meta(html)
    domain = _domain_from_linkedin_html(html)
    return logo, domain


# ─── Orchestrator ───────────────────────────────────────────────────────────
async def get_company_logo(
    session: aiohttp.ClientSession,
    company_name: str,
    sem: asyncio.Semaphore,
) -> dict:
    result = {"name": company_name, "logo": None, "source": "none", "domain": None}

    # ── Stage 1: Wikidata → Hunter → Favicon ──────────────────────────────
    domain = await _domain_from_wikidata(session, company_name)
    if domain:
        result["domain"] = domain
        hunter = _build_hunter_url(domain)
        if await _url_is_image(session, hunter):
            result["logo"] = hunter
            result["source"] = "wikidata"
            return result
        result["logo"] = _build_favicon_url(domain)
        result["source"] = "favicon"
        return result

    # ── Stage 2: Search (validated) → Hunter → Favicon ────────────────────
    domain = await _domain_from_search(session, company_name, sem)
    if domain:
        result["domain"] = domain
        hunter = _build_hunter_url(domain)
        if await _url_is_image(session, hunter):
            result["logo"] = hunter
            result["source"] = "search"
            return result
        result["logo"] = _build_favicon_url(domain)
        result["source"] = "favicon"
        return result

    # ── Stage 3: LinkedIn (last resort) ───────────────────────────────────
    li_logo, li_domain = await _linkedin_stage(session, company_name, sem)
    if li_logo:
        result["logo"] = li_logo
        result["source"] = "linkedin"
        result["domain"] = li_domain
        return result
    if li_domain:
        result["logo"] = _build_favicon_url(li_domain)
        result["source"] = "favicon"
        result["domain"] = li_domain
        return result

    return result


async def get_company_logos(
    names: list[str],
    concurrency: int = 8,
) -> list[dict]:
    sem = asyncio.Semaphore(concurrency)
    async with aiohttp.ClientSession() as session:
        tasks = [get_company_logo(session, n, sem) for n in names]
        return await asyncio.gather(*tasks, return_exceptions=False)
