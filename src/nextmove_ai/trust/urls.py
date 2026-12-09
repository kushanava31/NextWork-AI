"""Bounded, allowlisted HTTPS observations with DNS-pinned connections."""

import http.client
import ipaddress
import re
import socket
import ssl
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import BoundedSemaphore
from time import monotonic
from urllib.parse import SplitResult, urljoin, urlsplit

_MAX_URL = 2048
_MAX_BODY = 512 * 1024
_REDIRECTS = {301, 302, 303, 307, 308}
_HOSTNAME = re.compile(
    r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}$"
)
_DNS_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="trust-dns")
_DNS_SLOTS = BoundedSemaphore(2)
_TRANSITION = tuple(
    ipaddress.ip_network(network)
    for network in (
        "::/96",
        "::ffff:0:0/96",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "2001::/32",
        "2002::/16",
    )
)


class UnsafeURL(ValueError):
    """The URL is outside the rules for outbound requests."""


def parse_https(url: str) -> SplitResult:
    if (
        not url
        or len(url) > _MAX_URL
        or not url.isascii()
        or re.search(r"[\s\\\x00-\x1f\x7f]", url)
    ):
        raise UnsafeURL("Malformed or oversized HTTPS URL.")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        port = parts.port
    except ValueError as exc:
        raise UnsafeURL("URL authority is malformed.") from exc
    if (
        parts.scheme != "https"
        or not host
        or port not in {None, 443}
        or "@" in parts.netloc
    ):
        raise UnsafeURL("Use HTTPS on the default port without user credentials.")
    if not _HOSTNAME.fullmatch(host):
        raise UnsafeURL("The destination must be a fully qualified DNS hostname.")
    if host.endswith((".localhost", ".local", ".internal", ".home.arpa")):
        raise UnsafeURL("Local and internal DNS names are blocked.")
    return parts


def host_of(url: str | None) -> str | None:
    try:
        return parse_https(url or "").hostname
    except UnsafeURL:
        return None


def _resolve(host: str) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            item[4][0]
            for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        )
    )


def _public_addresses(addresses: tuple[str, ...]) -> tuple[str, ...]:
    if not addresses:
        raise OSError("The host has no DNS addresses.")
    for value in addresses:
        try:
            address = ipaddress.ip_address(value)
        except ValueError as exc:
            raise UnsafeURL("DNS returned an invalid address.") from exc
        if (
            "%" in value
            or not address.is_global
            or address.is_multicast
            or address.is_reserved
            or isinstance(address, ipaddress.IPv6Address)
            and any(address in net for net in _TRANSITION)
        ):
            raise UnsafeURL(
                "DNS resolved to a blocked non-public or transition address."
            )
    return addresses


@dataclass(frozen=True)
class Response:
    status: int
    location: str | None = None
    html: str | None = None
    truncated: bool = False


@dataclass(frozen=True)
class Observation:
    hops: tuple[str, ...] = ()
    status: int | None = None
    blocked: str | None = None
    diagnostic: str | None = None
    html: str | None = None
    truncated: bool = False


class _PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str, timeout: float) -> None:
        super().__init__(
            host, port=443, timeout=timeout, context=ssl.create_default_context()
        )
        self._address = address

    def connect(self) -> None:
        # Connect to the previously vetted numeric address. TLS peer validation
        # and SNI still use the original DNS hostname.
        address = ipaddress.ip_address(self._address)
        family = socket.AF_INET if address.version == 4 else socket.AF_INET6
        wire = socket.socket(family, socket.SOCK_STREAM)
        try:
            wire.settimeout(self.timeout)
            wire.connect((self._address, self.port))
            self.sock = self._context.wrap_socket(wire, server_hostname=self.host)
        except BaseException:
            wire.close()
            raise


def _request(
    parts: SplitResult, address: str, timeout: float, read_html: bool
) -> Response:
    target = parts.path or "/"
    if parts.query:
        target += f"?{parts.query}"
    connection = _PinnedConnection(parts.hostname or "", address, timeout)
    deadline = monotonic() + timeout
    try:
        connection.request(
            "GET",
            target,
            headers={
                "User-Agent": "NextWorkAI/0.1 link-verification",
                "Accept": "text/html, */*;q=0.1",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )
        with connection.getresponse() as response:
            location = response.getheader("Location")
            html = None
            truncated = False
            if (
                read_html
                and response.status == 200
                and "text/html" in response.getheader("Content-Type", "").lower()
                and response.getheader("Content-Encoding", "identity").lower()
                == "identity"
            ):
                data = bytearray()
                while len(data) <= _MAX_BODY:
                    if monotonic() >= deadline:
                        raise TimeoutError("HTML read exceeded its time budget.")
                    part = response.read1(min(16_384, _MAX_BODY + 1 - len(data)))
                    if not part:
                        break
                    data.extend(part)
                truncated = len(data) > _MAX_BODY
                html = data[:_MAX_BODY].decode("utf-8", errors="replace")
            return Response(response.status, location, html, truncated)
    finally:
        connection.close()


def probe_url(
    url: str,
    allowed_hosts: frozenset[str],
    *,
    read_html: bool = False,
    resolver: Callable[[str], tuple[str, ...]] = _resolve,
    request: Callable[[SplitResult, str, float, bool], Response] = _request,
    url_allowed: Callable[[str], bool] | None = None,
) -> Observation:
    """Follow at most three redirects, validating each destination before connecting."""
    hops = []
    current = url
    deadline = monotonic() + 8
    for step in range(4):
        try:
            parts = parse_https(current)
            host = parts.hostname or ""
            if host not in allowed_hosts:
                raise UnsafeURL(
                    f"Host {host} is outside the listing's trusted destinations."
                )
            if url_allowed and not url_allowed(current):
                raise UnsafeURL(
                    "The destination does not match the approved ATS tenant or posting."
                )
            hops.append(parts._replace(query="", fragment="").geturl())
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("Verification exceeded its time budget.")
            if not _DNS_SLOTS.acquire(blocking=False):
                raise TimeoutError("Name resolution is busy.")
            future = _DNS_POOL.submit(resolver, host)
            future.add_done_callback(lambda _: _DNS_SLOTS.release())
            addresses = _public_addresses(future.result(timeout=min(2, remaining)))
            if monotonic() >= deadline:
                raise TimeoutError("Verification exceeded its time budget.")
            # All DNS answers have been checked. The one chosen is supplied
            # directly to the transport, without a second hostname lookup.
            response = request(
                parts,
                addresses[0],
                max(0.01, min(3, deadline - monotonic())),
                read_html,
            )
        except UnsafeURL as exc:
            return Observation(tuple(hops), blocked=str(exc))
        except (OSError, http.client.HTTPException) as exc:
            return Observation(
                tuple(hops),
                diagnostic=f"Verification could not complete ({type(exc).__name__}).",
            )
        if response.status not in _REDIRECTS:
            return Observation(
                tuple(hops),
                response.status,
                html=response.html,
                truncated=response.truncated,
            )
        if not response.location or len(response.location) > _MAX_URL:
            return Observation(
                tuple(hops),
                response.status,
                diagnostic="Redirect location is missing or oversized.",
            )
        if step == 3:
            return Observation(
                tuple(hops), response.status, diagnostic="Redirect limit reached."
            )
        # Check the raw header before urljoin, whose parser can strip controls.
        if re.search(r"[\s\\\x00-\x1f\x7f]", response.location):
            return Observation(
                tuple(hops), blocked="Redirect location contains unsafe characters."
            )
        try:
            current = urljoin(current, response.location)
        except ValueError:
            return Observation(tuple(hops), blocked="Redirect authority is malformed.")
    raise RuntimeError("Unreachable redirect state.")
