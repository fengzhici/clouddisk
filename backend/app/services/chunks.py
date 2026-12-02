"""分片工具：5MB 定长切分、序校验、流式合并。"""
import hashlib
from pathlib import Path

from .. import config


def split_chunks(data: bytes, chunk_size: int | None = None) -> list[bytes]:
    size = chunk_size or config.CHUNK_SIZE
    return [data[i : i + size] for i in range(0, len(data), size)] or [b""]


def chunk_md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def file_md5(path: Path) -> str:
    md5 = hashlib.md5()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            md5.update(block)
    return md5.hexdigest()


def missing_indices(received: set[int], total: int) -> list[int]:
    return [i for i in range(total) if i not in received]


def is_contiguous(indices: set[int], total: int) -> bool:
    return len(indices) == total and indices == set(range(total))


def merge_parts(parts: list[Path], dest: Path) -> str:
    """parts 必须已按 idx 升序排列；返回合并后整文件 MD5。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    md5 = hashlib.md5()
    with dest.open("wb") as out:
        for part in parts:
            with part.open("rb") as src:
                for block in iter(lambda: src.read(1024 * 1024), b""):
                    md5.update(block)
                    out.write(block)
    return md5.hexdigest()