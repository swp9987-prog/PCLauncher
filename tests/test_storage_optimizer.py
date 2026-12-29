"""StorageOptimizer 단위 테스트 (드라이브 현황, 추가 정리, 대용량 파일 탐색, 안전 삭제)."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from unittest.mock import patch

from pclauncher.storage_optimizer import (
    StorageCleanupItem,
    StorageOptimizer,
    get_fixed_drives,
    move_to_recycle_bin,
    query_recycle_bin,
)


def test_get_fixed_drives_returns_valid_entries() -> None:
    drives = get_fixed_drives()
    assert len(drives) >= 1
    first = drives[0]
    assert first.total_bytes > 0
    assert first.free_bytes >= 0
    assert 0.0 <= first.percent <= 100.0


def test_query_recycle_bin_does_not_raise() -> None:
    size, count = query_recycle_bin()
    assert size >= 0
    assert count >= 0


def test_storage_optimizer_scan_and_clean_directory(tmp_path: Path) -> None:
    cache_a = tmp_path / "cache_a"
    cache_b = tmp_path / "cache_b"
    cache_a.mkdir()
    cache_b.mkdir()

    f1 = cache_a / "f1.bin"
    f2 = cache_b / "locked.bin"
    f1.write_bytes(b"1" * 1000)
    f2.write_bytes(b"2" * 2000)

    item = StorageCleanupItem(
        id="test_browser",
        name="Test Browser Cache",
        description="test",
        kind="directory",
        raw_paths=(str(cache_a), str(cache_b)),
    )
    opt = StorageOptimizer(items=[item])

    scan = opt.scan_item(item)
    assert scan.exists is True
    assert scan.file_count == 2
    assert scan.size_bytes == 3000

    real_remove = os.remove

    def guarded_remove(path: str) -> None:
        if Path(path).name == "locked.bin":
            raise PermissionError("Locked")
        real_remove(path)

    with patch("os.remove", side_effect=guarded_remove):
        clean = opt.clean_item(item)

    assert clean.freed_bytes == 1000
    assert clean.deleted_files == 1
    assert clean.skipped_files == 1
    assert not f1.exists()
    assert f2.exists()
    assert cache_a.exists()
    assert cache_b.exists()


def test_find_large_files_filters_sorts_and_skips_protected(tmp_path: Path) -> None:
    (tmp_path / "small.bin").write_bytes(b"x" * 100)
    (tmp_path / "medium.bin").write_bytes(b"x" * 2000)
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "huge.bin").write_bytes(b"x" * 5000)

    # 보호 폴더 이름(Windows) 내부는 skip_protected_dirs=True일 때 제외됨
    protected = tmp_path / "Windows"
    protected.mkdir()
    (protected / "sys_big.bin").write_bytes(b"x" * 9000)

    results = StorageOptimizer.find_large_files(
        roots=[tmp_path],
        min_size_bytes=1000,
        limit=10,
        skip_protected_dirs=True,
    )
    names = [r.name for r in results]
    assert names == ["huge.bin", "medium.bin"]
    assert results[0].size_bytes == 5000
    assert results[1].size_bytes == 2000


def test_find_large_files_respects_cancel_event(tmp_path: Path) -> None:
    (tmp_path / "big.bin").write_bytes(b"x" * 4000)
    cancel = threading.Event()
    cancel.set()

    results = StorageOptimizer.find_large_files(
        roots=[tmp_path],
        min_size_bytes=1000,
        cancel_event=cancel,
    )
    assert results == []


def test_move_to_recycle_bin_missing_file(tmp_path: Path) -> None:
    ok, msg = move_to_recycle_bin(tmp_path / "not_there.dat")
    assert ok is False
    assert "존재하지" in msg
