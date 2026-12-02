import hashlib

CHUNK = 256 * 1024


def _upload(client, auth, data: bytes, name: str = "demo.bin"):
    md5 = hashlib.md5(data).hexdigest()
    r = client.post(
        "/api/files/init",
        json={"name": name, "size": len(data), "md5": md5},
        headers=auth,
    )
    assert r.status_code == 200, r.text
    info = r.json()
    for idx in range(info["total"]):
        part = data[idx * CHUNK : (idx + 1) * CHUNK]
        r = client.put(
            f"/api/files/{info['file_id']}/chunks/{idx}",
            content=part,
            headers={**auth, "X-Chunk-MD5": hashlib.md5(part).hexdigest()},
        )
        assert r.status_code == 200, r.text
    r = client.post(f"/api/files/{info['file_id']}/complete", headers=auth)
    assert r.status_code == 200, r.text
    return info, md5


def test_full_upload_download_share(client, auth):
    data = b"clouddisk-" * 60000  # 约 600KB，3 个分片
    info, md5 = _upload(client, auth, data)

    r = client.get("/api/files", headers=auth)
    assert r.status_code == 200
    assert any(f["id"] == info["file_id"] and f["md5"] == md5 for f in r.json())

    r = client.get(f"/api/files/{info['file_id']}/download", headers=auth)
    assert r.status_code == 200
    assert r.content == data

    r = client.post(f"/api/files/{info['file_id']}/share", json={}, headers=auth)
    assert r.status_code == 200
    token = r.json()["token"]

    r = client.get(f"/api/s/{token}")
    assert r.status_code == 200 and r.json()["size"] == len(data)
    assert client.get(f"/api/s/{token}/download").content == data


def test_instant_upload_same_md5(client, auth):
    data = b"instant-" * 40000
    first, md5 = _upload(client, auth, data, "a.bin")

    r = client.post(
        "/api/files/init",
        json={"name": "b.bin", "size": len(data), "md5": md5},
        headers=auth,
    )
    assert r.status_code == 200
    assert r.json()["exists"] is True
    assert r.json()["file_id"] != first["file_id"]
    # 秒传文件可直接下载
    assert client.get(f"/api/files/{r.json()['file_id']}/download", headers=auth).content == data


def test_resume_reports_uploaded_chunks(client, auth):
    data = b"resume-" * 50000
    md5 = hashlib.md5(data).hexdigest()
    r = client.post(
        "/api/files/init", json={"name": "r.bin", "size": len(data), "md5": md5}, headers=auth
    )
    fid = r.json()["file_id"]
    part = data[:CHUNK]
    client.put(
        f"/api/files/{fid}/chunks/0",
        content=part,
        headers={**auth, "X-Chunk-MD5": hashlib.md5(part).hexdigest()},
    )
    r = client.post(
        "/api/files/init", json={"name": "r.bin", "size": len(data), "md5": md5}, headers=auth
    )
    assert r.json()["exists"] is False
    assert 0 in r.json()["uploaded"]


def test_trash_and_restore(client, auth):
    data = b"trash-" * 30000
    info, md5 = _upload(client, auth, data, "t.bin")
    assert client.delete(f"/api/files/{info['file_id']}", headers=auth).status_code == 200
    trashed = client.get("/api/files?status_filter=trash", headers=auth).json()
    assert any(f["id"] == info["file_id"] for f in trashed)
    assert client.post(f"/api/files/{info['file_id']}/restore", headers=auth).status_code == 200
    assert client.get(f"/api/files/{info['file_id']}/download", headers=auth).status_code == 200


def test_admin_stats(client, auth):
    r = client.get("/api/admin/stats", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["ring"]["vnodes_per_node"] == 150
    assert set(body["ring"]["nodes"]) == {"minio-1", "minio-2", "minio-3"}
    assert "hit_rate" in body["cache"]


def test_chunk_md5_mismatch_rejected(client, auth):
    data = b"bad-" * 1000
    md5 = hashlib.md5(data).hexdigest()
    r = client.post(
        "/api/files/init", json={"name": "x.bin", "size": len(data), "md5": md5}, headers=auth
    )
    fid = r.json()["file_id"]
    r = client.put(
        f"/api/files/{fid}/chunks/0",
        content=data,
        headers={**auth, "X-Chunk-MD5": "0" * 32},
    )
    assert r.status_code == 422