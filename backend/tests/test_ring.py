from app.services.ring import HashRing


def test_ring_locates_and_distributes():
    ring = HashRing(["minio-1", "minio-2", "minio-3"])
    keys = [f"chunk-{i}" for i in range(3000)]
    dist = ring.distribution(keys)
    assert set(dist) == {"minio-1", "minio-2", "minio-3"}
    for count in dist.values():
        assert 800 < count < 1200, dist
    # 同一 key 多次定位结果稳定
    assert len({ring.locate("chunk-42") for _ in range(10)}) == 1


def test_add_node_moves_minority():
    ring = HashRing(["minio-1", "minio-2", "minio-3"])
    keys = [f"key-{i}" for i in range(5000)]
    before = {k: ring.locate(k) for k in keys}
    ring.add_node("minio-4")
    moved = sum(before[k] != ring.locate(k) for k in keys)
    ratio = moved / len(keys)
    assert 0.10 < ratio < 0.40, ratio


def test_remove_node_and_restore():
    ring = HashRing(["a", "b", "c"])
    ring.remove_node("b")
    assert "b" not in ring.nodes
    assert all(ring.locate(f"k{i}") in {"a", "c"} for i in range(200))
    ring.add_node("b")
    assert "b" in ring.nodes