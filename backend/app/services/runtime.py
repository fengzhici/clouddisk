"""进程内单例：哈希环、对象存储、LRU 缓存、限流器。"""
from .. import config
from .cache import LRUCache
from .ratelimit import RateLimiter
from .ring import HashRing
from .storage import LocalStorage

ring = HashRing(config.NODES, vnodes=150)
storage = LocalStorage(config.DATA_DIR / "nodes")
cache = LRUCache(capacity=2000)
limiter = RateLimiter(
    capacity=config.RATE_CAPACITY, rate=config.RATE_RATE, redis_url=config.REDIS_URL or None
)
