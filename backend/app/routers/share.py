import time

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import File, Share

router = APIRouter(prefix="/api/s", tags=["share"])


@router.get("/{token}")
def open_share(token: str, db: Session = Depends(get_db)):
    share = db.scalar(select(Share).where(Share.token == token))
    if share is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "share not found")
    if share.expires_at < int(time.time()):
        raise HTTPException(status.HTTP_410_GONE, "share link expired")
    f = db.get(File, share.file_id)
    if f is None or f.status != "ready":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "file not available")
    return {
        "name": f.name,
        "size": f.size,
        "md5": f.md5,
        "download_url": f"/api/s/{token}/download",
        "expires_at": share.expires_at,
    }


@router.get("/{token}/download")
def download_share(token: str, db: Session = Depends(get_db)):
    share = db.scalar(select(Share).where(Share.token == token))
    if share is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "share not found")
    if share.expires_at < int(time.time()):
        raise HTTPException(status.HTTP_410_GONE, "share link expired")
    f = db.get(File, share.file_id)
    if f is None or f.status != "ready":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "file not available")

    from fastapi.responses import StreamingResponse
    from urllib.parse import quote

    from ..services.runtime import storage

    fh = storage.open(f.node, f.object_key)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.name)}",
        "Content-Length": str(f.size),
    }
    return StreamingResponse(fh, media_type="application/octet-stream", headers=headers)