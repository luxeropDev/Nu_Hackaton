"""Auditable login limiter: Redis is required in production, memory is dev-only."""

import socket
import time
from collections import defaultdict, deque

from .config import APP_ENV, LOGIN_RATE_LIMIT, LOGIN_RATE_WINDOW_SECONDS, REDIS_URL


class LoginRateLimiter:
    def __init__(self, redis_url=REDIS_URL, production=APP_ENV == "production"):
        self.production = production
        self.redis_url = redis_url
        self.attempts = defaultdict(deque)
        self.client = None
        if redis_url:
            self.client = RedisCounter(redis_url)

    def allow(self, key: str) -> bool:
        if self.client:
            try:
                bucket = f"audioprotocol:login:{key}"
                count = self.client.increment(bucket, LOGIN_RATE_WINDOW_SECONDS)
                return count <= LOGIN_RATE_LIMIT
            except Exception:
                if self.production:
                    # A production deployment must not silently become fail-open.
                    return False
        if self.production:
            return False
        queue = self.attempts[key]
        cutoff = time.monotonic() - LOGIN_RATE_WINDOW_SECONDS
        while queue and queue[0] < cutoff:
            queue.popleft()
        if len(queue) >= LOGIN_RATE_LIMIT:
            return False
        queue.append(time.monotonic())
        return True


class RedisCounter:
    """Minimal RESP client for INCR/EXPIRE; passwords are never stored as values."""

    def __init__(self, url):
        from urllib.parse import urlparse

        parsed = urlparse(url)
        if parsed.scheme != "redis" or not parsed.hostname:
            raise ValueError("REDIS_URL must use redis://host:port/db")
        self.host, self.port = parsed.hostname, parsed.port or 6379
        self.database = (parsed.path or "/0").lstrip("/")

    @staticmethod
    def _command(*parts):
        values = [str(x).encode() for x in parts]
        return b"*%d\r\n" % len(values) + b"".join(
            b"$%d\r\n%s\r\n" % (len(value), value) for value in values
        )

    def increment(self, key, ttl):
        with socket.create_connection((self.host, self.port), timeout=1) as sock:
            stream = sock.makefile("rwb")
            for command in (("SELECT", self.database), ("INCR", key)):
                stream.write(self._command(*command))
                stream.flush()
                line = stream.readline()
                if not line or line.startswith(b"-"):
                    raise ConnectionError("Redis command failed")
                if command[0] == "INCR":
                    count = int(line[1:])
            if count == 1:
                stream.write(self._command("EXPIRE", key, ttl))
                stream.flush()
                if stream.readline().startswith(b"-"):
                    raise ConnectionError("Redis expire failed")
            return count
