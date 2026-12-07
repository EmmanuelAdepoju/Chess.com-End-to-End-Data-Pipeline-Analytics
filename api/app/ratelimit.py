"""Per-client rate limits: token buckets held in this instance's memory.

Each Cloud Run instance keeps its own buckets, so the effective limit is
(limit x instances); with max 3 instances that's acceptable and costs nothing,
unlike a Firestore counter (a write per request).
"""

from __future__ import annotations

import ipaddress
import threading
import time
from collections import OrderedDict
from typing import Callable

from starlette.requests import Request

Network = ipaddress.IPv4Network | ipaddress.IPv6Network

# Where Firebase Hosting's requests to Cloud Run come from: Google's own
# front-end ranges (www.gstatic.com/ipranges/goog.json), which Cloud customers
# can't rent. Observed Dec 2026: 142.250.32.x and 66.249.93.x, a different
# address on almost every request.
FIREBASE_HOSTING_NETS: tuple[Network, ...] = (
    ipaddress.ip_network("142.250.0.0/15"),
    ipaddress.ip_network("66.249.64.0/19"),
)


def parse_nets(value: str) -> tuple[Network, ...]:
    return tuple(ipaddress.ip_network(v.strip()) for v in value.split(",") if v.strip())


class RateLimited(Exception):
    def __init__(self, retry_after: float) -> None:
        super().__init__(f"retry after {retry_after:.0f}s")
        self.retry_after = retry_after


class RateLimiter:
    """`capacity` tokens per key, refilled continuously over `period` seconds."""

    def __init__(
        self,
        capacity: int,
        period: float,
        *,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._capacity = float(capacity)
        self._rate = capacity / period  # tokens per second
        self._max_keys = max_keys
        self._clock = clock
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()  # key -> (tokens, updated)
        self._lock = threading.Lock()

    def take(self, key: str) -> None:
        """Spend one token for `key`, or raise RateLimited with the wait until the next one."""
        now = self._clock()
        with self._lock:
            tokens, updated = self._buckets.pop(key, (self._capacity, now))
            tokens = min(self._capacity, tokens + (now - updated) * self._rate)
            allowed = tokens >= 1
            if allowed:
                tokens -= 1
            self._buckets[key] = (tokens, now)  # most recently used last
            while len(self._buckets) > self._max_keys:
                self._buckets.popitem(last=False)  # forget the least recently seen client
        if not allowed:
            raise RateLimited((1 - tokens) / self._rate)


def client_ip(request: Request, trusted_hops: int, proxies: tuple[Network, ...] = ()) -> str:
    """The caller's IP, read from X-Forwarded-For.

    Each proxy appends the address it received the request from, so entries a
    client sends itself sit on the left and can't be trusted. With
    `trusted_hops` proxies in front of us (1 for Cloud Run alone), the real
    client is that many entries from the right.

    The API is reached two ways. Through Firebase Hosting, Hosting replaces the
    header with the visitor's address and Cloud Run appends Hosting's:
    `<visitor>, <hosting>`. Directly, Cloud Run appends the caller's address to
    whatever the caller sent: `<anything>, <caller>`. So step one entry left
    only when the trusted entry is one of `proxies` (Hosting's ranges); a
    direct caller can't make Cloud Run append a Google address.
    """
    forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if trusted_hops <= 0 or len(forwarded) < trusted_hops:
        return request.client.host if request.client else "unknown"
    i = len(forwarded) - trusted_hops
    if i > 0 and _in(forwarded[i], proxies):
        i -= 1
    return forwarded[i]


def _in(address: str, nets: tuple[Network, ...]) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in net for net in nets)
