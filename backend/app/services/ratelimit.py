"""令牌桶限流：Redis Lua 优先，未配置 Redis 时退化为进程内实现。"""
import threading
import time

from .. import config

LUA = """
local cap  = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local now  = tonumber(ARGV[3])
local t = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(t[1]) or cap
local ts = tonumber(t[2]) or now
tokens = math.min(cap, tokens + (now - ts) * rate)
local ok = 0
if tokens >= 1 then tokens = tokens - 1; ok = 1 end
redis.call('HMSET', KEYS[1], 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', KEYS[1], 300)
return ok
"""


class TokenBucket:
    def __init__(self, capacity: int = 120, rate: float = 2.0):
        self.capacity = float(capacity)
        self.rate = float(rate)
        self.tokens = float(capacity)
        self.updated = time.monotonic()
        self._lock = threading.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
        self.updated = now

    def allow(self, cost: float = 1.0) -> tuple[bool, float]:
        with self._lock:
            self._refill()
            if self.tokens >= cost:
                self.tokens -= cost
                return True, 0.0
            return False, round((cost - self.tokens) / self.rate, 3)


class RateLimiter:
    def __init__(self, capacity: int = 120, rate: float = 2.0, redis_url: str | None = None):
        self.capacity = capacity
        self.rate = rate
        self._buckets: dict[str, TokenBucket] = {}
        self._lock = threading.Lock()
        self.accepted = 0
        self.rejected = 0
        self._redis = None
        if redis_url:
            try:
                import redis

                client = redis.Redis.from_url(
                    redis_url, socket_connect_timeout=0.3, socket_timeout=0.3, decode_responses=True
                )
                client.ping()
                self._redis = client
            except Exception:  # Redis 不可用时继续用进程内桶
                self._redis = None

    @property
    def backend(self) -> str:
        return "redis" if self._redis is not None else "memory"

    def check(self, key: str, cost: float = 1.0) -> tuple[bool, float]:
        if self._redis is not None:
            try:
                ok = bool(
                    self._redis.eval(LUA, 1, f"rl:{key}", self.capacity, self.rate, time.time())
                )
            except Exception:
                self._redis = None
            else:
                self._count(ok)
                return ok, 0.0 if ok else 1.0

        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = TokenBucket(self.capacity, self.rate)
                self._buckets[key] = bucket
        ok, wait = bucket.allow(cost)
        self._count(ok)
        return ok, wait

    def _count(self, ok: bool) -> None:
        with self._lock:
            if ok:
                self.accepted += 1
            else:
                self.rejected += 1

    def snapshot(self) -> dict:
        total = self.accepted + self.rejected
        return {
            "backend": self.backend,
            "buckets": len(self._buckets),
            "accepted": self.accepted,
            "rejected": self.rejected,
            "reject_rate": round(self.rejected / total * 100, 2) if total else 0.0,
        }