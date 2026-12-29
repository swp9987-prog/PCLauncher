"""CacheCleaner 스캔 및 안전 정리(잠금 파일 건너뛰기 포함) 단위 테스트."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

from pclauncher.cache_cleaner import DEFAULT_CACHE_TARGETS, CacheCleaner, CacheTarget


def test_default_cache_targets_match_brief() -> None:
    raw_paths = [t.raw_path for t in DEFAULT_CACHE_TARGETS]
    assert r"%LOCALAPPDATA%\Temp" in raw_paths
    assert r"%LOCALAPPDATA%\NVIDIA\DXCache" in raw_paths
    assert r"%LOCALAPPDATA%\D3DSCache" in raw_paths
    assert r"C:\ProgramData\NVIDIA Corporation\Downloader" in raw_paths


def test_scan_and_clean_deletes_files_and_keeps_root(tmp_path: Path) -> None:
    cache_dir = tmp_path / "mock_cache"
    sub_dir = cache_dir / "nested"
    sub_dir.mkdir(parents=True)

    f1 = cache_dir / "a.tmp"
    f2 = sub_dir / "b.tmp"
    f1.write_bytes(b"x" * 1024)
    f2.write_bytes(b"y" * 2048)

    target = CacheTarget(id="mock", name="Mock Cache", description="test", raw_path=str(cache_dir))
    cleaner = CacheCleaner(targets=[target])

    scan = cleaner.scan_target(target)
    assert scan.exists is True
    assert scan.file_count == 2
    assert scan.size_bytes == 3072

    clean = cleaner.clean_target(target)
    assert clean.deleted_files == 2
    assert clean.freed_bytes == 3072
    assert clean.skipped_files == 0
    assert cache_dir.exists()  # 루트 캐시 폴더 자체는 유지
    assert not sub_dir.exists()  # 비워진 하위 폴더는 정리됨


def test_clean_skips_locked_files_safely(tmp_path: Path) -> None:
    cache_dir = tmp_path / "locked_cache"
    cache_dir.mkdir()
    ok_file = cache_dir / "deletable.tmp"
    locked_file = cache_dir / "in_use.lock"
    ok_file.write_bytes(b"a" * 500)
    locked_file.write_bytes(b"b" * 700)

    target = CacheTarget(id="locked", name="Locked Cache", description="test", raw_path=str(cache_dir))
    cleaner = CacheCleaner(targets=[target])

    real_remove = os.remove

    def guarded_remove(path: str) -> None:
        if Path(path).name == "in_use.lock":
            raise PermissionError("File is in use by another process")
        real_remove(path)

    with patch("os.remove", side_effect=guarded_remove):
        res = cleaner.clean_target(target)

    assert res.error is None
    assert res.deleted_files == 1
    assert res.freed_bytes == 500
    assert res.skipped_files == 1
    assert locked_file.exists()
    assert not ok_file.exists()


def test_scan_missing_directory(tmp_path: Path) -> None:
    target = CacheTarget(
        id="missing",
        name="Missing",
        description="test",
        raw_path=str(tmp_path / "does_not_exist"),
    )
    cleaner = CacheCleaner(targets=[target])
    scan = cleaner.scan_target(target)
    assert scan.exists is False
    assert scan.size_bytes == 0
    assert scan.file_count == 0
