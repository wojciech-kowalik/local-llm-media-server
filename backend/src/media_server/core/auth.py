import hmac
import logging
import threading
import time
from collections import deque
from typing import Callable, Deque, Dict, Optional

from fastapi import Header, HTTPException, Request

log = logging.getLogger("media_server.auth")


class ApiKeyAuth:
    """FastAPI dependency: `Authorization: Bearer <key>` check. An empty key disables authentication.

    Only the Bearer scheme (case-insensitive) is accepted; a bare token or another scheme gets a 401 with
    `WWW-Authenticate: Bearer`. Failed attempts are throttled per client IP: after `max_failures` failures
    within `window_s` seconds every request from that IP gets a 429 until the oldest failure ages out.
    """

    def __init__(self, api_key: str, max_failures: int = 10, window_s: float = 60.0,
                 clock: Callable[[], float] = time.monotonic):
        self._key = api_key.encode()
        self._max = max_failures
        self._window = window_s
        self._clock = clock
        self._failures: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()       # sync dependencies run in a threadpool; guards _failures

    def __call__(self, request: Request, authorization: Optional[str] = Header(None)) -> None:
        if not self._key:
            return
        ip = request.client.host if request.client else "unknown"
        now = self._clock()
        with self._lock:
            retry_after = self._retry_after(ip, now)
        if retry_after:
            raise HTTPException(status_code=429, detail="too many failed attempts, try again later",
                                headers={"Retry-After": str(retry_after)})
        if not self._valid(authorization):
            with self._lock:
                self._record_failure(ip, now)
            raise HTTPException(status_code=401, detail="invalid or missing API key",
                                headers={"WWW-Authenticate": "Bearer"})

    def _valid(self, authorization: Optional[str]) -> bool:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer":
            return False
        return hmac.compare_digest(token.strip().encode(), self._key)

    def _recent(self, ip: str, now: float) -> Deque[float]:
        q = self._failures.get(ip)
        if q is None:
            return deque()
        while q and now - q[0] >= self._window:
            q.popleft()
        if not q:
            del self._failures[ip]          # keeps the table from growing with every IP ever seen
        return q

    def _retry_after(self, ip: str, now: float) -> int:
        q = self._recent(ip, now)
        if len(q) < self._max:
            return 0
        return max(1, int(q[0] + self._window - now) + 1)

    def _record_failure(self, ip: str, now: float) -> None:
        q = self._recent(ip, now)
        q.append(now)
        self._failures[ip] = q
        log.warning("rejected API key from %s (%d failed in the last %ds)", ip, len(q), int(self._window))
