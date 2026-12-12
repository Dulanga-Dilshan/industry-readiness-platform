"""Bounded HTTP reads for logo discovery with public-only connector resolution."""

import asyncio
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult

MAX_REDIRECTS = 3
MAX_PAGE = 512 * 1024
MAX_IMAGE = 256 * 1024
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
IPV6_TRANSLATION = tuple(ipaddress.ip_network(net) for net in ("64:ff9b::/96", "64:ff9b:1::/48"))


def public_ip(address):
    if "%" in address:
        return False
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.is_site_local or ip.sixtofour or ip.teredo or any(ip in net for net in IPV6_TRANSLATION):
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def safe_host(url):
    if not isinstance(url, str) or len(url) > 2048 or any(ord(c) <= 32 or c == "\\" for c in url):
        return None
    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.port not in (None, 80 if parsed.scheme == "http" else 443)):
            return None
        host = parsed.hostname.rstrip(".").lower()
        if "%" in host:
            return None
        try:
            return host if public_ip(host) else None
        except ValueError:
            host = host.encode("idna").decode("ascii")
            if "." in host and len(host) <= 253 and all(DNS_LABEL.fullmatch(label) for label in host.split(".")):
                return host
    except (ValueError, UnicodeError):
        return None
    return None


def host_matches(host, domain):
    return bool(host and (host == domain or host.endswith("." + domain)))


class PublicResolver(AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_UNSPEC):
        rows = await asyncio.get_running_loop().getaddrinfo(host, port, family=family, type=socket.SOCK_STREAM)
        # Return only results from this checked lookup. The connector uses numeric
        # addresses from these records, with the original hostname for TLS.
        if not rows or any(not public_ip(row[4][0]) for row in rows):
            raise OSError("nonpublic logo address")
        return [ResolveResult(hostname=host, host=address[0], port=address[1], family=af,
                              proto=proto, flags=socket.AI_NUMERICHOST)
                for af, _, proto, _, address in rows]

    async def close(self):
        pass


def logo_session(limit):
    connector = aiohttp.TCPConnector(resolver=PublicResolver(), limit=limit, use_dns_cache=False)
    return aiohttp.ClientSession(connector=connector, cookie_jar=aiohttp.DummyCookieJar(), trust_env=False,
                                 auto_decompress=False, headers={"User-Agent": "IRP-LogoDiscovery/2.0",
                                                                 "Accept-Encoding": "identity"})


async def fetch(session, url, *, limit=MAX_PAGE, allowed=None, params=None, timeout=4):
    """Validate every hop, reject HTTPS downgrades, and cap decoded bytes."""
    if not safe_host(url):
        return None
    try:
        async def read():
            nonlocal url, params
            for _ in range(MAX_REDIRECTS + 1):
                host = safe_host(url)
                if not host or (allowed and not allowed(host)):
                    return None
                async with session.get(url, params=params, allow_redirects=False,
                                       timeout=aiohttp.ClientTimeout(total=timeout)) as response:
                    params = None
                    if response.status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location or any(ord(c) <= 32 or c == "\\" for c in location):
                            return None
                        next_url = urljoin(url, location)
                        if urlsplit(url).scheme == "https" and urlsplit(next_url).scheme != "https":
                            return None
                        url = next_url
                        continue
                    if (response.status != 200 or (response.content_length or 0) > limit
                            or response.headers.get("Content-Encoding", "identity").lower() != "identity"):
                        return None
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(16384):
                        if len(body) + len(chunk) > limit:
                            return None
                        body.extend(chunk)
                    return bytes(body), str(response.url)
        return await asyncio.wait_for(read(), timeout)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, OSError):
        return None
