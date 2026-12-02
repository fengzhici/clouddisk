"""LRU 元数据缓存：哈希表 + 双向链表，get/put O(1)。"""
from dataclasses import dataclass


class _Node:
    __slots__ = ("key", "value", "prev", "next")

    def __init__(self, key=None, value=None):
        self.key, self.value = key, value
        self.prev = self.next = None


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return round(self.hits / total * 100, 2) if total else 0.0


class LRUCache:
    def __init__(self, capacity: int = 2000):
        self.capacity = capacity
        self.map: dict[str, _Node] = {}
        self.head, self.tail = _Node(), _Node()
        self.head.next, self.tail.prev = self.tail, self.head
        self.stats = CacheStats()

    def _remove(self, node: _Node) -> None:
        node.prev.next = node.next
        node.next.prev = node.prev

    def _add_head(self, node: _Node) -> None:
        node.next = self.head.next
        node.prev = self.head
        self.head.next.prev = node
        self.head.next = node

    def get(self, key: str):
        node = self.map.get(key)
        if node is None:
            self.stats.misses += 1
            return None
        self._remove(node)
        self._add_head(node)
        self.stats.hits += 1
        return node.value

    def put(self, key: str, value) -> None:
        node = self.map.get(key)
        if node is not None:
            node.value = value
            self._remove(node)
            self._add_head(node)
            return
        node = _Node(key, value)
        self.map[key] = node
        self._add_head(node)
        if len(self.map) > self.capacity:
            old = self.tail.prev
            self._remove(old)
            del self.map[old.key]
            self.stats.evictions += 1

    def delete(self, key: str) -> None:
        node = self.map.pop(key, None)
        if node is not None:
            self._remove(node)

    def __len__(self) -> int:
        return len(self.map)

    def snapshot(self) -> dict:
        return {
            "capacity": self.capacity,
            "size": len(self.map),
            "hits": self.stats.hits,
            "misses": self.stats.misses,
            "evictions": self.stats.evictions,
            "hit_rate": self.stats.hit_rate,
        }