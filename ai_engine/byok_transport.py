"""Restrict user-configured model endpoints to public HTTPS connections."""

import asyncio
import ipaddress
import socket

import httpx


class UnsafeModelEndpoint(httpx.ConnectError):
    """The endpoint did not resolve exclusively to public IP addresses."""


def parse_base_url(value: str) -> httpx.URL:
    url = httpx.URL(value)
    if (
        url.scheme != "https"
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        raise ValueError("Expected a public HTTPS base URL.")
    return url


def is_public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if not address.is_global or address.is_multicast or address.is_reserved:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        # Exclude mapped and transition ranges that can embed a different destination.
        return (
            address in ipaddress.IPv6Network("2000::/3")
            and address.sixtofour is None
            and address.teredo is None
        )
    return True


class PublicModelTransport(httpx.AsyncHTTPTransport):
    validate_url = staticmethod(parse_base_url)

    def __init__(self, *, limits: httpx.Limits = httpx.Limits()) -> None:
        super().__init__(trust_env=False, limits=limits)

    async def resolve(self, url: httpx.URL) -> list[str]:
        records = await asyncio.get_running_loop().getaddrinfo(
            url.raw_host.decode("ascii"), url.port or (443 if url.scheme == "https" else 80),
            family=socket.AF_UNSPEC, type=socket.SOCK_STREAM,
        )
        return list(dict.fromkeys(record[4][0] for record in records))

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        self.validate_url(str(url))
        addresses = await self.resolve(url)
        if not addresses or not all(is_public_address(ip) for ip in addresses):
            raise UnsafeModelEndpoint("Endpoint resolves to a non-public address.", request=request)

        # Dial a checked numeric IP directly. Keep the original host for TLS verification
        # and the HTTP Host header. A second DNS lookup could return a different address.
        address = next((ip for ip in addresses if ":" not in ip), addresses[0])
        pinned = httpx.Request(
            request.method,
            url.copy_with(host=address),
            headers=request.headers,
            stream=request.stream,
            extensions={**request.extensions, "sni_hostname": url.raw_host.decode("ascii")},
        )
        return await super().handle_async_request(pinned)
