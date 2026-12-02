"""Locust 压测：列表读多写少，配合 E1/E4 实验。运行：
    locust -f scripts/locustfile.py --host http://127.0.0.1:8000
"""
import random
import string

from locust import HttpUser, between, task


def rand_name(n=8):
    return "".join(random.choices(string.ascii_lowercase, k=n))


class CloudDiskUser(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self):
        self.username = f"load_{rand_name(10)}"
        self.password = "loadtest123"
        self.client.post("/api/auth/register", json={"username": self.username, "password": self.password})
        r = self.client.post("/api/auth/login", json={"username": self.username, "password": self.password})
        token = r.json().get("token", "")
        self.client.headers.update({"Authorization": f"Bearer {token}"})

    @task(8)
    def list_files(self):
        self.client.get("/api/files", name="/api/files")

    @task(2)
    def health(self):
        self.client.get("/healthz", name="/healthz")