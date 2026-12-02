"""E1/E2 benchmark: real upload throughput against a running local server.

Usage:
  python bench_e1.py --base http://127.0.0.1:8010 --out e1.json

The script creates one user per configuration, uploads unique files
(each file carries a random 16-byte prefix so MD5 differs), and records
per-file completion latency and per-chunk PUT latency.
"""
import argparse
import asyncio
import hashlib
import json
import os
import random
import statistics
import time

import httpx

CHUNK = 5 * 1024 * 1024


def p95(values):
    if not values:
        return 0.0
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(0.95 * (len(s) - 1)))))
    return s[k]


def make_template(path, size):
    if os.path.exists(path) and os.path.getsize(path) == size:
        return
    block = os.urandom(4 * 1024 * 1024)
    with open(path, "wb") as f:
        left = size
        while left > 0:
            n = min(left, len(block))
            f.write(block[:n])
            left -= n


def file_md5(path, size, prefix):
    h = hashlib.md5(prefix)
    left = size - len(prefix)
    with open(path, "rb") as f:
        f.seek(len(prefix))
        while left > 0:
            b = f.read(min(left, 4 * 1024 * 1024))
            if not b:
                break
            h.update(b)
            left -= len(b)
    return h.hexdigest()


async def upload_one(client, token, path, size, prefix, chunk_lat):
    name = f"bench-{random.randrange(1 << 30)}.bin"
    md5 = await asyncio.to_thread(file_md5, path, size, prefix)
    headers = {"Authorization": f"Bearer {token}"}
    t0 = time.perf_counter()
    r = await client.post(
        "/api/files/init",
        json={"name": name, "size": size, "md5": md5},
        headers=headers,
    )
    r.raise_for_status()
    init = r.json()
    if init.get("exists"):
        return time.perf_counter() - t0, 0
    fid = init["file_id"]
    total = init["total"]
    sent = 0
    for idx in range(total):
        start = idx * CHUNK
        end = min(size, start + CHUNK)
        if idx == 0:
            with open(path, "rb") as f:
                f.seek(len(prefix))
                data = prefix + f.read(end - len(prefix))
        else:
            with open(path, "rb") as f:
                f.seek(start)
                data = f.read(end - start)
        cm = hashlib.md5(data).hexdigest()
        t1 = time.perf_counter()
        r = await client.put(
            f"/api/files/{fid}/chunks/{idx}",
            content=data,
            headers={**headers, "X-Chunk-MD5": cm},
        )
        r.raise_for_status()
        chunk_lat.append(time.perf_counter() - t1)
        sent += len(data)
    r = await client.post(f"/api/files/{fid}/complete", headers=headers)
    r.raise_for_status()
    return time.perf_counter() - t0, sent


async def new_user(client, tag):
    name = f"bench_{tag}_{random.randrange(1 << 30)}"
    r = await client.post("/api/auth/register", json={"username": name, "password": "benchpass"})
    r.raise_for_status()
    r = await client.post("/api/auth/login", json={"username": name, "password": "benchpass"})
    r.raise_for_status()
    return r.json()["token"]


async def run_config(client, size, conc, rounds, template):
    tag = f"{size}_{conc}"
    token = await new_user(client, tag)
    headers = {"Authorization": f"Bearer {token}"}
    lat, chunk_lat, sent_total = [], [], 0
    t_all = time.perf_counter()
    for _ in range(rounds):
        tasks = []
        for _ in range(conc):
            prefix = os.urandom(16)
            tasks.append(upload_one(client, token, template, size, prefix, chunk_lat))
        for coro in asyncio.as_completed(tasks):
            dt, sent = await coro
            lat.append(dt)
            sent_total += sent
    wall = time.perf_counter() - t_all
    mb = sent_total / 1024 / 1024
    res = {
        "size_mb": size // 1024 // 1024,
        "concurrency": conc,
        "rounds": rounds,
        "files": len(lat),
        "bytes": sent_total,
        "wall_s": wall,
        "throughput_mbps": mb / wall if wall else 0,
        "p95_s": p95(lat),
        "median_s": statistics.median(lat),
        "file_latencies_s": lat,
        "chunk_p95_ms": p95(chunk_lat) * 1000,
        "chunk_samples": len(chunk_lat),
    }
    print(json.dumps({k: v for k, v in res.items() if k != "file_latencies_s"}, ensure_ascii=False), flush=True)
    return res


async def run_e2(client, size, template):
    """Instant upload after delete, and resume from a half-finished upload."""
    token = await new_user(client, "e2")
    headers = {"Authorization": f"Bearer {token}"}
    prefix = os.urandom(16)
    md5 = await asyncio.to_thread(file_md5, template, size, prefix)
    name = "e2.bin"
    t0 = time.perf_counter()
    r = await client.post("/api/files/init", json={"name": name, "size": size, "md5": md5}, headers=headers)
    init = r.json()
    fid = init["file_id"]
    for idx in range(init["total"]):
        start = idx * CHUNK
        end = min(size, start + CHUNK)
        if idx == 0:
            with open(template, "rb") as f:
                f.seek(16)
                data = prefix + f.read(end - 16)
        else:
            with open(template, "rb") as f:
                f.seek(start)
                data = f.read(end - start)
        r = await client.put(
            f"/api/files/{fid}/chunks/{idx}",
            content=data,
            headers={**headers, "X-Chunk-MD5": hashlib.md5(data).hexdigest()},
        )
        r.raise_for_status()
    r = await client.post(f"/api/files/{fid}/complete", headers=headers)
    r.raise_for_status()
    first_s = time.perf_counter() - t0

    # instant upload: same content, same user
    t0 = time.perf_counter()
    r = await client.post("/api/files/init", json={"name": "e2-copy.bin", "size": size, "md5": md5}, headers=headers)
    instant = r.json()
    instant_s = time.perf_counter() - t0

    # resume: new user, upload half, re-init, continue
    token2 = await new_user(client, "e2r")
    h2 = {"Authorization": f"Bearer {token2}"}
    r = await client.post("/api/files/init", json={"name": "e2r.bin", "size": size, "md5": md5}, headers=h2)
    init2 = r.json()
    fid2 = init2["file_id"]
    half = max(1, init2["total"] // 2)
    for idx in range(half):
        start = idx * CHUNK
        end = min(size, start + CHUNK)
        if idx == 0:
            with open(template, "rb") as f:
                f.seek(16)
                data = prefix + f.read(end - 16)
        else:
            with open(template, "rb") as f:
                f.seek(start)
                data = f.read(end - start)
        r = await client.put(
            f"/api/files/{fid2}/chunks/{idx}",
            content=data,
            headers={**h2, "X-Chunk-MD5": hashlib.md5(data).hexdigest()},
        )
        r.raise_for_status()
    t0 = time.perf_counter()
    r = await client.post("/api/files/init", json={"name": "e2r.bin", "size": size, "md5": md5}, headers=h2)
    resumed = r.json()
    for idx in resumed["uploaded"]:
        pass
    for idx in range(half, init2["total"]):
        start = idx * CHUNK
        end = min(size, start + CHUNK)
        with open(template, "rb") as f:
            f.seek(start)
            data = f.read(end - start)
        r = await client.put(
            f"/api/files/{fid2}/chunks/{idx}",
            content=data,
            headers={**h2, "X-Chunk-MD5": hashlib.md5(data).hexdigest()},
        )
        r.raise_for_status()
    r = await client.post(f"/api/files/{fid2}/complete", headers=h2)
    r.raise_for_status()
    resume_s = time.perf_counter() - t0

    return {
        "size_mb": size // 1024 // 1024,
        "total_chunks": init["total"],
        "first_upload_s": first_s,
        "instant_upload_s": instant_s,
        "instant_exists": instant.get("exists"),
        "resume_uploaded": len(resumed.get("uploaded", [])),
        "resume_s": resume_s,
        "reused_ratio": len(resumed.get("uploaded", [])) / max(1, init["total"]),
    }


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8010")
    ap.add_argument("--out", default="e1.json")
    ap.add_argument("--sizes", default="100,500,1024")
    ap.add_argument("--conc", default="1,4,8")
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()

    sizes = [int(x) * 1024 * 1024 for x in args.sizes.split(",")]
    concs = [int(x) for x in args.conc.split(",")]
    workdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(workdir, exist_ok=True)
    # reduce rounds for large files and high concurrency
    rounds = {}
    for size in sizes:
        mb = size // 1024 // 1024
        for c in concs:
            if args.quick:
                rounds[(size, c)] = 1
            elif mb <= 100:
                rounds[(size, c)] = {1: 5, 4: 3, 8: 2}[c]
            elif mb <= 500:
                rounds[(size, c)] = {1: 3, 4: 2, 8: 2}[c]
            else:
                rounds[(size, c)] = {1: 2, 4: 2, 8: 1}[c]

    limits = httpx.Limits(max_connections=64, max_keepalive_connections=32)
    timeout = httpx.Timeout(1200.0)
    results = {"e1": [], "e2": None, "machine": {}}
    async with httpx.AsyncClient(base_url=args.base, limits=limits, timeout=timeout) as client:
        for size in sizes:
            template = os.path.join(workdir, f"template_{size}.bin")
            make_template(template, size)
            for c in concs:
                res = await run_config(client, size, c, rounds[(size, c)], template)
                results["e1"].append(res)
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(results, f, ensure_ascii=False, indent=1)
        # E2 on 1GB
        big = 1024 * 1024 * 1024
        template = os.path.join(workdir, "template_1073741824.bin")
        if not os.path.exists(template):
            make_template(template, big)
        results["e2"] = await run_e2(client, big, template)
        print(json.dumps(results["e2"], ensure_ascii=False), flush=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    asyncio.run(main())