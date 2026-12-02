"""E4: LRU vs FIFO hit rate on a Zipf trace, plus token-bucket accuracy."""
import argparse
import json
import sys
import time
from collections import OrderedDict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.cache import LRUCache  # noqa: E402
from app.services.ratelimit import RateLimiter  # noqa: E402


class FIFOCache:
    def __init__(self, capacity):
        self.capacity = capacity
        self.data = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key):
        if key in self.data:
            self.hits += 1
            return self.data[key]
        self.misses += 1
        return None

    def put(self, key, value):
        if key in self.data:
            return
        self.data[key] = value
        if len(self.data) > self.capacity:
            self.data.popitem(last=False)


def run_cache(trace, capacity):
    lru = LRUCache(capacity)
    fifo = FIFOCache(capacity)
    for k in trace:
        key = str(k)
        v = lru.get(key)
        if v is None:
            lru.put(key, key)
        v = fifo.get(key)
        if v is None:
            fifo.put(key, key)
    return {
        "capacity": capacity,
        "lru_hit_pct": round(lru.stats.hits / len(trace) * 100, 2),
        "fifo_hit_pct": round(fifo.hits / len(trace) * 100, 2),
        "lru_evictions": lru.stats.evictions,
        "fifo_evictions": max(0, len(fifo.data) - capacity),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="e4.json")
    ap.add_argument("--requests", type=int, default=100_000)
    ap.add_argument("--files", type=int, default=100_000)
    ap.add_argument("--alpha", type=float, default=1.1)
    args = ap.parse_args()

    rng = np.random.default_rng(20261123)
    trace = (rng.zipf(args.alpha, args.requests) % args.files).astype(int)
    result = {
        "trace": {
            "requests": args.requests,
            "files": args.files,
            "alpha": args.alpha,
            "unique_files": int(len(set(trace.tolist()))),
        },
        "cache": [],
        "ratelimit": {},
    }
    for cap in (500, 1000, 2000, 4000):
        row = run_cache(trace, cap)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        result["cache"].append(row)

    limiter = RateLimiter(capacity=120, rate=2.0, redis_url=None)
    accepted = rejected = 0
    first_reject = None
    t0 = time.perf_counter()
    for i in range(200):
        ok, wait = limiter.check("bench-user")
        if ok:
            accepted += 1
        else:
            rejected += 1
            if first_reject is None:
                first_reject = i + 1
        target = t0 + (i + 1) * 0.05
        delay = target - time.perf_counter()
        if delay > 0:
            time.sleep(delay)
    elapsed = time.perf_counter() - t0
    result["ratelimit"] = {
        "capacity": 120,
        "rate_per_s": 2.0,
        "requests": 200,
        "window_s": round(elapsed, 2),
        "accepted": accepted,
        "rejected": rejected,
        "reject_pct": round(rejected / 200 * 100, 2),
        "first_reject_at": first_reject,
        "backend": limiter.backend,
    }
    print(json.dumps(result["ratelimit"], ensure_ascii=False), flush=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()