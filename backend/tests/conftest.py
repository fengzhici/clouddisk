import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="clouddisk-test-")
os.environ["CLOUDDISK_DATA"] = _TMP
os.environ["CLOUDDISK_DB"] = f"sqlite:///{_TMP}/test.db"
os.environ["CLOUDDISK_CHUNK_SIZE"] = str(256 * 1024)
os.environ["CLOUDDISK_RATE_CAPACITY"] = "10000"
os.environ["CLOUDDISK_RATE_RATE"] = "10000"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    init_db()
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def auth(client):
    r = client.post("/api/auth/register", json={"username": "alice", "password": "secret123"})
    assert r.status_code == 201, r.text
    r = client.post("/api/auth/login", json={"username": "alice", "password": "secret123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}