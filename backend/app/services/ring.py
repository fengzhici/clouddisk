"""一致性哈希环：150 个虚拟节点/物理节点，顺时针查找 O(log V)。"""
import bisect
import hashlib


class HashRing:
    def __init__(self, nodes=(), vnodes: int = 150):
        self.vnodes = vnodes
        self.nodes: set[str] = set()
        self._ring: list[int] = []
        self._owner: dict[int, str] = {}
        for node in nodes:
            self.add_node(node)

    @staticmethod
    def _hash(key: str) -> int:
        return int(hashlib.md5(key.encode("utf-8")).hexdigest()[:8], 16)

    def add_node(self, node: str) -> None:
        if node in self.nodes:
            return
        self.nodes.add(node)
        for i in range(self.vnodes):
            h = self._hash(f"{node}#{i}")
            bisect.insort(self._ring, h)
            self._owner[h] = node

    def remove_node(self, node: str) -> None:
        if node not in self.nodes:
            return
        self.nodes.discard(node)
        for i in range(self.vnodes):
            h = self._hash(f"{node}#{i}")
            if self._owner.get(h) != node:
                continue
            self._owner.pop(h, None)
            pos = bisect.bisect_left(self._ring, h)
            if pos < len(self._ring) and self._ring[pos] == h:
                self._ring.pop(pos)

    def locate(self, key: str) -> str:
        if not self._ring:
            raise ValueError("hash ring is empty")
        h = self._hash(key)
        pos = bisect.bisect_left(self._ring, h)
        if pos == len(self._ring):
            pos = 0
        return self._owner[self._ring[pos]]

    def distribution(self, keys) -> dict[str, int]:
        counts = {node: 0 for node in self.nodes}
        for key in keys:
            counts[self.locate(key)] += 1
        return counts