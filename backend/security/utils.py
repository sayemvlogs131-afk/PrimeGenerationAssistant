from __future__ import annotations

import ipaddress
import secrets
import time
from collections import deque
from typing import Deque

from fastapi import HTTPException, Request

# Tailscale Funnel forwards requests to uvicorn on loopback, so the direct
# peer is a local proxy. Any non-local peer is already the real client (either
# a direct client or an address rewritten by uvicorn's proxy-headers
# middleware).
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window = window_seconds
        self._hits: dict[str, Deque[float]] = {}
        self._last_prune = time.time()

    def _prune(self, now: float) -> None:
        for key in list(self._hits):
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if not q:
                self._hits.pop(key, None)
        self._last_prune = now

    def check(self, key: str) -> None:
        now = time.time()
        if len(self._hits) > 5000 or now - self._last_prune > self.window:
            self._prune(now)
        q = self._hits.get(key)
        if q is None:
            q = deque()
            self._hits[key] = q
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.max_requests:
            raise HTTPException(status_code=429, detail="Too many requests. Please slow down.")
        q.append(now)


def _valid_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def _is_loopback_ip(value: str | None) -> bool:
    if not value:
        return False
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return value.strip().lower() in _LOOPBACK_HOSTS
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else ""
    peer_ip = _valid_ip(peer)
    if peer_ip and not _is_loopback_ip(peer_ip):
        return peer_ip
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        # The trusted local proxy appends the address it actually saw at the
        # right-hand end of X-Forwarded-For. Reading from the right prevents
        # clients from spoofing their bucket with a forged leading entry.
        for candidate in reversed(forwarded.split(",")):
            ip = _valid_ip(candidate)
            if ip:
                return ip
    return peer_ip or peer or "unknown"


def new_state() -> str:
    return secrets.token_urlsafe(24)
