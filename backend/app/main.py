import os
from contextlib import asynccontextmanager
from collections import Counter

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from . import config
from .db import SessionLocal, init_db
from .models import User
from .routers import admin, auth, files, share
from .security import hash_password

_requests: Counter = Counter()


def _seed_demo():
    # 演示账号默认关闭：只有显式设置 CLOUDDISK_SEED_DEMO=true 才创建，
    # 避免公开部署时留下 demo/demo123 弱口令入口。
    if os.getenv("CLOUDDISK_SEED_DEMO", "false").lower() not in ("1", "true", "yes"):
        return
    with SessionLocal() as db:
        if not db.query(User).filter_by(username="demo").first():
            db.add(User(username="demo", password_hash=hash_password("demo123"),
                        quota=config.QUOTA_BYTES))
            db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    _seed_demo()
    yield


app = FastAPI(title="CloudDisk API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def count_requests(request: Request, call_next):
    response = await call_next(request)
    _requests[(request.method, request.url.path, response.status_code)] += 1
    return response


app.include_router(auth.router)
app.include_router(files.router)
app.include_router(share.router)
app.include_router(admin.router)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/metrics", response_class=PlainTextResponse)
def metrics():
    lines = [
        "# HELP clouddisk_requests_total HTTP requests by method, path and status",
        "# TYPE clouddisk_requests_total counter",
    ]
    for (method, path, status), count in sorted(_requests.items()):
        lines.append(
            f'clouddisk_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}'
        )
    return "\n".join(lines) + "\n"