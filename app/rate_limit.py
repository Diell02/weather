from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response


@dataclass
class Bucket:
    window_start: float
    count: int


class RateLimitMiddleware(BaseHTTPMiddleware):

    def __init__(self, app, limit: int):
        super().__init__(app)
        self.limit = limit
        self.window_seconds = 60
        self.buckets: Dict[str, Bucket] = {}
        self.max_bucket_age_seconds = 180
        self.prune_every_seconds = 30
        self._last_prune = 0.0

    def _prune(self, now: float) -> None:
        cutoff = now - self.max_bucket_age_seconds
        for ip, bucket in list(self.buckets.items()):
            if bucket.window_start < cutoff:
                del self.buckets[ip]

    async def dispatch(self, request: Request, call_next) -> Response:
        client_ip = request.client.host if request.client else "unknown"
        now = time.time()

        if (now - self._last_prune) >= self.prune_every_seconds:
            self._prune(now)
            self._last_prune = now

        b = self.buckets.get(client_ip)
        if not b or (now - b.window_start) >= self.window_seconds:
            b = Bucket(window_start=now, count=0)
            self.buckets[client_ip] = b

        b.count += 1
        if b.count > self.limit:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded ({self.limit}/min)"},
            )

        return await call_next(request)
