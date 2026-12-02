from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import File, User
from ..services.runtime import cache, limiter, ring

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/stats")
def stats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    by_status = dict(
        db.execute(select(File.status, func.count()).group_by(File.status)).all()
    )
    sample = [f"key-{i}" for i in range(1000)]
    dist = ring.distribution(sample)
    return {
        "users": db.scalar(select(func.count()).select_from(User)),
        "files": by_status,
        "storage_bytes": db.scalar(select(func.coalesce(func.sum(File.size), 0)).where(File.status == "ready")),
        "cache": cache.snapshot(),
        "rate_limit": limiter.snapshot(),
        "ring": {
            "vnodes_per_node": ring.vnodes,
            "nodes": sorted(ring.nodes),
            "sample_1000": dist,
        },
    }