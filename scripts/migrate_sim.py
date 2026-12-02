"""扩容迁移模拟：取模 vs 一致性哈希，输出迁移片数、比例、耗时与负载标准差。

用法：python scripts/migrate_sim.py --chunks 100000
"""
import argparse
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.services.ring import HashRing  # noqa: E402


def modulo_map(keys: list[str], n: int) -> dict[str, int]:
    return {k: zlib_crc(k) % n for k in keys}


def zlib_crc(key: str) -> int:
    import zlib

    return zlib.crc32(key.encode())


def summarize(before: dict, after: dict, elapsed: float) -> dict:
    moved = sum(before[k] != after[k] for k in before)
    counts = Counter(after.values())
    values = list(counts.values())
    return {
        "moved": moved,
        "ratio": round(moved / len(before), 4),
        "elapsed_s": round(elapsed, 3),
        "load_std_pct": round(statistics.pstdev(values) / statistics.mean(values) * 100, 2),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunks", type=int, default=100_000)
    ap.add_argument("--vnodes", type=int, default=150)
    args = ap.parse_args()

    keys = [f"chunk-{i}" for i in range(args.chunks)]
    result = {}

    t0 = time.perf_counter()
    before = modulo_map(keys, 3)
    after = modulo_map(keys, 4)
    result["modulo"] = summarize(before, after, time.perf_counter() - t0)

    ring = HashRing(["minio-1", "minio-2", "minio-3"], vnodes=args.vnodes)
    before = {k: ring.locate(k) for k in keys}
    t0 = time.perf_counter()
    ring.add_node("minio-4")
    after = {k: ring.locate(k) for k in keys}
    result["consistent_hash"] = summarize(before, after, time.perf_counter() - t0)
    result["consistent_hash"]["vnodes_per_node"] = args.vnodes

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()