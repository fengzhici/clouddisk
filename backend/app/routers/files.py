import math
import secrets
import time
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..db import get_db
from ..deps import current_user
from ..models import File, FileChunk, Share, UploadSession, User
from ..schemas import InitUploadIn, ShareIn
from ..services import chunks as chunk_ops
from ..services.runtime import cache, limiter, ring, storage

router = APIRouter(prefix="/api/files", tags=["files"])


def _owned(db: Session, user: User, file_id: int) -> File:
    f = db.get(File, file_id)
    if f is None or f.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "file not found")
    return f


def _rate_limit(user: User = Depends(current_user)) -> User:
    ok, wait = limiter.check(str(user.id))
    if not ok:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "rate limit exceeded",
            headers={"Retry-After": str(int(wait) + 1)},
        )
    return user


@router.post("/init")
def init_upload(
    body: InitUploadIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.used + body.size > user.quota:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "quota exceeded")

    total = max(1, math.ceil(body.size / config.CHUNK_SIZE))

    ready = db.scalar(
        select(File)
        .where(
            File.owner_id == user.id,
            File.md5 == body.md5,
            File.size == body.size,
            File.status == "ready",
        )
        .limit(1)
    )
    if ready is not None:
        clone = File(
            owner_id=user.id,
            name=body.name,
            size=body.size,
            md5=body.md5,
            object_key=ready.object_key,
            node=ready.node,
            status="ready",
        )
        db.add(clone)
        db.commit()
        return {
            "exists": True,
            "file_id": clone.id,
            "total": 0,
            "chunk_size": config.CHUNK_SIZE,
            "uploaded": [],
        }

    pending = db.scalar(
        select(File)
        .where(
            File.owner_id == user.id,
            File.md5 == body.md5,
            File.size == body.size,
            File.status == "uploading",
        )
        .limit(1)
    )
    if pending is not None:
        f = pending
        session = db.scalar(select(UploadSession).where(UploadSession.file_id == f.id))
    else:
        f = File(owner_id=user.id, name=body.name, size=body.size, md5=body.md5, status="uploading")
        db.add(f)
        db.flush()
        session = UploadSession(
            file_id=f.id,
            owner_id=user.id,
            total=total,
            chunk_size=config.CHUNK_SIZE,
            status="open",
        )
        db.add(session)
        db.commit()

    uploaded = sorted(
        c.idx for c in db.scalars(select(FileChunk).where(FileChunk.file_id == f.id))
    )
    return {
        "exists": False,
        "file_id": f.id,
        "total": total,
        "chunk_size": config.CHUNK_SIZE,
        "uploaded": uploaded,
    }


@router.put("/{file_id}/chunks/{idx}")
async def upload_chunk(
    file_id: int,
    idx: int,
    request: Request,
    x_chunk_md5: str | None = Header(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    f = _owned(db, user, file_id)
    if f.status != "uploading":
        raise HTTPException(status.HTTP_409_CONFLICT, "file is not uploading")
    session = db.scalar(select(UploadSession).where(UploadSession.file_id == f.id))
    if session is None or idx < 0 or idx >= session.total:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid chunk index")

    data = await request.body()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "empty chunk")
    digest = chunk_ops.chunk_md5(data)
    if x_chunk_md5 and x_chunk_md5.lower() != digest:
        raise HTTPException(422, "chunk md5 mismatch")

    node = ring.locate(f"{f.id}:{idx}")
    key = f"chunks/{f.id}/{idx}"
    storage.put(node, key, data)

    old = db.scalar(
        select(FileChunk).where(FileChunk.file_id == f.id, FileChunk.idx == idx)
    )
    if old is not None:
        db.delete(old)
        db.flush()
    db.add(
        FileChunk(
            file_id=f.id,
            idx=idx,
            size=len(data),
            md5=digest,
            node=node,
            object_key=key,
        )
    )
    db.commit()
    received = db.scalar(
        select(func.count()).select_from(FileChunk).where(FileChunk.file_id == f.id)
    )
    return {"idx": idx, "md5": digest, "received": received, "total": session.total}


@router.post("/{file_id}/complete")
def complete_upload(
    file_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    f = _owned(db, user, file_id)
    session = db.scalar(select(UploadSession).where(UploadSession.file_id == f.id))
    if session is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "no upload session")

    rows = list(
        db.scalars(select(FileChunk).where(FileChunk.file_id == f.id).order_by(FileChunk.idx))
    )
    indices = {r.idx for r in rows}
    if not chunk_ops.is_contiguous(indices, session.total):
        missing = chunk_ops.missing_indices(indices, session.total)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"missing chunks: {missing[:20]}",
        )

    node = ring.locate(f"file:{f.id}")
    key = f"files/{f.id}"
    md5 = storage.merge(node, key, [storage.path(r.node, r.object_key) for r in rows])
    if md5 != f.md5:
        storage.delete(node, key)
        raise HTTPException(422, "file md5 mismatch")

    f.status = "ready"
    f.node = node
    f.object_key = key
    session.status = "done"
    user.used += f.size
    for r in rows:
        storage.delete(r.node, r.object_key)
        db.delete(r)
    db.commit()
    cache.delete(f"file:{f.id}")
    return {"file_id": f.id, "md5": md5, "size": f.size, "node": node}


@router.get("")
def list_files(
    status_filter: str = "ready",
    user: User = Depends(_rate_limit),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(File)
        .where(File.owner_id == user.id, File.status == status_filter)
        .order_by(File.id.desc())
    )
    return [
        {
            "id": f.id,
            "name": f.name,
            "size": f.size,
            "md5": f.md5,
            "status": f.status,
            "node": f.node,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in rows
    ]


@router.get("/{file_id}/download")
def download(
    file_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    f = _owned(db, user, file_id)
    if f.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "file is not ready")
    fh = storage.open(f.node, f.object_key)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.name)}",
        "Content-Length": str(f.size),
    }
    return StreamingResponse(fh, media_type="application/octet-stream", headers=headers)


@router.delete("/{file_id}")
def move_to_trash(
    file_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    f = _owned(db, user, file_id)
    if f.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "file is not ready")
    f.status = "trash"
    f.deleted_at = datetime.now(timezone.utc)
    db.commit()
    cache.delete(f"file:{f.id}")
    return {"file_id": f.id, "status": f.status}


@router.post("/{file_id}/restore")
def restore(
    file_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    f = _owned(db, user, file_id)
    if f.status != "trash":
        raise HTTPException(status.HTTP_409_CONFLICT, "file is not in trash")
    f.status = "ready"
    f.deleted_at = None
    db.commit()
    return {"file_id": f.id, "status": f.status}


@router.post("/{file_id}/share")
def create_share(
    file_id: int,
    body: ShareIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    f = _owned(db, user, file_id)
    if f.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "file is not ready")
    hours = body.ttl_hours or config.SHARE_TTL_HOURS
    token = secrets.token_urlsafe(9)
    share = Share(file_id=f.id, token=token, expires_at=int(time.time()) + hours * 3600)
    db.add(share)
    db.commit()
    return {
        "token": token,
        "url": f"/api/s/{token}",
        "expires_at": share.expires_at,
    }

