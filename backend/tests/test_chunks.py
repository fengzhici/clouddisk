import hashlib

from app.services.chunks import (
    is_contiguous,
    merge_parts,
    missing_indices,
    split_chunks,
)


def test_split_and_merge_roundtrip(tmp_path):
    data = bytes(range(256)) * 40  # 10240 B
    parts = split_chunks(data, chunk_size=4096)
    assert [len(p) for p in parts] == [4096, 4096, 2048]

    paths = []
    for i, part in enumerate(parts):
        p = tmp_path / f"part-{i}"
        p.write_bytes(part)
        paths.append(p)

    dest = tmp_path / "merged.bin"
    md5 = merge_parts(paths, dest)
    assert dest.read_bytes() == data
    assert md5 == hashlib.md5(data).hexdigest()


def test_contiguity_checks():
    assert is_contiguous({0, 1, 2}, 3)
    assert not is_contiguous({0, 2}, 3)
    assert missing_indices({0, 2}, 3) == [1]