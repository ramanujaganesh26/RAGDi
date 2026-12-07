"""Redis-backed sliding-window rate limiter with safe in-memory fallback."""

from __future__ import annotations

import time
from collections import defaultdict, deque

import redis.asyncio as aioredis

from ragdi.core.config import get_settings
from ragdi.core.exceptions import RateLimitError
from ragdi.observability.logging import get_logger

logger = get_logger(__name__)


class RateLimiter:
    """Sliding-window rate limiter using Redis sorted sets or local fallback."""

    def __init__(self) -> None:
        self._redis: aioredis.Redis | None = None
        self._local_windows: dict[str, deque[float]] = defaultdict(deque)

    async def _get_redis(self) -> aioredis.Redis | None:
        settings = get_settings()
        if settings.app_env == "test":
            return None
        if self._redis is None:
            try:
                self._redis = aioredis.from_url(
                    settings.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=0.5,
                    socket_timeout=0.5,
                )
            except Exception:
                return None
        return self._redis

    async def check_limit(self, key: str, limit: int, window_seconds: int = 60) -> None:
        """Raise RateLimitError if key exceeds `limit` requests in `window_seconds`."""
        now = time.time()
        window_start = now - window_seconds
        client = await self._get_redis()
        if client is not None:
            try:
                pipe = client.pipeline()
                redis_key = f"ragdi:rl:{key}"
                pipe.zremrangebyscore(redis_key, 0, window_start)
                pipe.zadd(redis_key, {f"{now}": now})
                pipe.zcard(redis_key)
                pipe.expire(redis_key, window_seconds + 5)
                results = await pipe.execute()
                count = int(results[2])
                if count > limit:
                    raise RateLimitError(
                        "Too many requests; please retry shortly.",
                        details={"limit": limit, "window_seconds": window_seconds},
                    )
                return
            except RateLimitError:
                raise
            except Exception as exc:
                logger.warning("redis_rate_limiter_fallback", error=str(exc))

        dq = self._local_windows[key]
        while dq and dq[0] <= window_start:
            dq.popleft()
        dq.append(now)
        if len(dq) > limit:
            raise RateLimitError(
                "Too many requests; please retry shortly.",
                details={"limit": limit, "window_seconds": window_seconds},
            )


rate_limiter = RateLimiter()
