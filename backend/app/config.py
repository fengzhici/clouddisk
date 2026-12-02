import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("CLOUDDISK_DATA", str(BASE_DIR / "data")))
DATABASE_URL = os.getenv("CLOUDDISK_DB", f"sqlite:///{DATA_DIR / 'clouddisk.db'}")
SECRET_KEY = os.getenv("CLOUDDISK_SECRET", "dev-secret-change-me")
TOKEN_TTL = int(os.getenv("CLOUDDISK_TOKEN_TTL", "86400"))
CHUNK_SIZE = int(os.getenv("CLOUDDISK_CHUNK_SIZE", str(5 * 1024 * 1024)))
RATE_CAPACITY = int(os.getenv("CLOUDDISK_RATE_CAPACITY", "120"))
RATE_RATE = float(os.getenv("CLOUDDISK_RATE_RATE", "2"))
NODES = [n.strip() for n in os.getenv("CLOUDDISK_NODES", "minio-1,minio-2,minio-3").split(",") if n.strip()]
SHARE_TTL_HOURS = int(os.getenv("CLOUDDISK_SHARE_TTL", "24"))
REDIS_URL = os.getenv("CLOUDDISK_REDIS_URL", "")

QUOTA_BYTES = int(os.getenv("CLOUDDISK_QUOTA", str(10 * 1024**3)))
