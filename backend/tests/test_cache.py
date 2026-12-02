from app.services.cache import LRUCache
from app.services.ratelimit import RateLimiter, TokenBucket


def test_lru_evicts_least_recently_used():
    c = LRUCache(capacity=2)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1  # a 变为最近使用
    c.put("c", 3)  # 淘汰 b
    assert c.get("b") is None
    assert c.get("a") == 1 and c.get("c") == 3
    assert c.stats.evictions == 1


def test_hit_rate():
    c = LRUCache(capacity=10)
    c.put("k", "v")
    for _ in range(3):
        c.get("k")
    c.get("missing")
    assert c.stats.hits == 3 and c.stats.misses == 1
    assert c.stats.hit_rate == 75.0


def test_token_bucket_capacity_and_refill():
    b = TokenBucket(capacity=5, rate=1)
    assert all(b.allow()[0] for _ in range(5))
    ok, wait = b.allow()
    assert not ok and wait > 0


def test_limiter_counts_rejections():
    lim = RateLimiter(capacity=2, rate=0.001)
    assert lim.check("u1")[0]
    assert lim.check("u1")[0]
    assert not lim.check("u1")[0]
    snap = lim.snapshot()
    assert snap["accepted"] == 2 and snap["rejected"] == 1