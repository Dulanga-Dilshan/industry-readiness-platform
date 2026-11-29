"""Client address behind a proxy."""

from ipaddress import ip_address, ip_network

from fastapi import Request

from core.config import get_settings


def _trusted(value: str, networks: list) -> bool:
    try:
        address = ip_address(value)
    except ValueError:
        return False
    return any(address in network for network in networks)


def client_ip(request: Request) -> str:
    """The caller's address. X-Forwarded-For is read only when the direct peer is listed in
    TRUSTED_PROXIES; then the right-most address that is not itself a trusted proxy wins
    (anything to the left of it can be made up by the caller)."""
    peer = request.client.host if request.client else "unknown"
    networks = [ip_network(n, strict=False) for n in get_settings().trusted_proxies]
    if not _trusted(peer, networks):
        return peer
    forwarded = ",".join(request.headers.getlist("x-forwarded-for"))
    for hop in reversed([h.strip() for h in forwarded.split(",") if h.strip()]):
        try:
            ip_address(hop)
        except ValueError:
            break
        if not _trusted(hop, networks):
            return hop
    return peer
