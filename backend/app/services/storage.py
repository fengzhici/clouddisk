"""本地目录模拟 MinIO 三节点：data/nodes/<node>/<key>。"""
import hashlib
import shutil
from pathlib import Path


class LocalStorage:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, node: str, key: str) -> Path:
        p = self.root / node / key
        if not p.resolve().is_relative_to((self.root / node).resolve()):
            raise ValueError("invalid object key")
        return p

    def put(self, node: str, key: str, data: bytes) -> str:
        p = self._path(node, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return hashlib.md5(data).hexdigest()

    def get(self, node: str, key: str) -> bytes:
        return self._path(node, key).read_bytes()

    def open(self, node: str, key: str):
        return self._path(node, key).open("rb")

    def exists(self, node: str, key: str) -> bool:
        return self._path(node, key).exists()

    def merge(self, node: str, key: str, parts: list[Path]) -> str:
        """按顺序流式合并分片，返回整文件 MD5。"""
        p = self._path(node, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        md5 = hashlib.md5()
        with p.open("wb") as out:
            for part in parts:
                with Path(part).open("rb") as src:
                    while True:
                        block = src.read(1024 * 1024)
                        if not block:
                            break
                        md5.update(block)
                        out.write(block)
        return md5.hexdigest()

    def delete(self, node: str, key: str) -> None:
        p = self._path(node, key)
        if p.exists():
            p.unlink()

    def remove_tree(self, node: str, key_prefix: str) -> None:
        p = self._path(node, key_prefix)
        if p.is_dir():
            shutil.rmtree(p)

    def path(self, node: str, key: str) -> Path:
        return self._path(node, key)