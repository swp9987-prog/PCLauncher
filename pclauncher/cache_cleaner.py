"""원클릭 안전 캐시 스캔 및 정리 모듈."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List

from pclauncher.utils import expand_path


@dataclass(frozen=True)
class CacheTarget:
    """안전 캐시 정리 대상 경로 정의."""

    id: str
    name: str
    description: str
    raw_path: str

    @property
    def resolved_path(self) -> Path:
        return expand_path(self.raw_path)


@dataclass
class CacheScanResult:
    """단일 캐시 경로 스캔 결과."""

    target: CacheTarget
    exists: bool
    size_bytes: int
    file_count: int
    error: str | None = None


@dataclass
class CacheCleanResult:
    """단일 캐시 경로 정리 결과."""

    target: CacheTarget
    freed_bytes: int
    deleted_files: int
    deleted_dirs: int
    skipped_files: int
    error: str | None = None


DEFAULT_CACHE_TARGETS: List[CacheTarget] = [
    CacheTarget(
        id="user_temp",
        name="Windows 사용자 임시 파일",
        description="앱 설치·실행 중 생성된 임시 파일 (사용 중인 파일은 자동 보호)",
        raw_path=r"%LOCALAPPDATA%\Temp",
    ),
    CacheTarget(
        id="nvidia_dxcache",
        name="NVIDIA DirectX 셰이더 캐시",
        description="오래된 DirectX 셰이더 캐시 (게임 재실행 시 자동 재생성)",
        raw_path=r"%LOCALAPPDATA%\NVIDIA\DXCache",
    ),
    CacheTarget(
        id="d3ds_cache",
        name="Direct3D 셰이더 캐시 (D3DSCache)",
        description="Windows Direct3D 셰이더 캐시 (필요 시 자동 재생성)",
        raw_path=r"%LOCALAPPDATA%\D3DSCache",
    ),
    CacheTarget(
        id="nvidia_downloader",
        name="NVIDIA 드라이버 다운로드 캐시",
        description="이미 설치된 NVIDIA 드라이버/업데이트 임시 다운로드 파일",
        raw_path=r"C:\ProgramData\NVIDIA Corporation\Downloader",
    ),
]


class CacheCleaner:
    """지정된 캐시 디렉터리들의 용량 스캔과 안전 정리를 수행합니다."""

    def __init__(self, targets: List[CacheTarget] | None = None) -> None:
        self.targets: List[CacheTarget] = list(targets) if targets is not None else list(DEFAULT_CACHE_TARGETS)

    def scan_target(self, target: CacheTarget) -> CacheScanResult:
        """단일 캐시 경로의 현재 누적 용량과 파일 수를 스캔합니다."""
        root = target.resolved_path
        if not root.exists():
            return CacheScanResult(target=target, exists=False, size_bytes=0, file_count=0)

        total_bytes = 0
        file_count = 0
        try:
            for dirpath, _, filenames in os.walk(root, onerror=lambda _e: None):
                for filename in filenames:
                    file_path = os.path.join(dirpath, filename)
                    try:
                        if os.path.islink(file_path):
                            continue
                        total_bytes += os.path.getsize(file_path)
                        file_count += 1
                    except OSError:
                        continue
            return CacheScanResult(
                target=target,
                exists=True,
                size_bytes=total_bytes,
                file_count=file_count,
            )
        except OSError as exc:
            return CacheScanResult(
                target=target,
                exists=True,
                size_bytes=total_bytes,
                file_count=file_count,
                error=str(exc),
            )

    def scan_all(
        self,
        on_progress: Callable[[CacheScanResult], None] | None = None,
    ) -> List[CacheScanResult]:
        """모든 등록된 캐시 경로를 스캔합니다."""
        results: List[CacheScanResult] = []
        for target in self.targets:
            res = self.scan_target(target)
            results.append(res)
            if on_progress:
                on_progress(res)
        return results

    def clean_target(self, target: CacheTarget) -> CacheCleanResult:
        """단일 캐시 경로 내부 파일들을 안전하게 정리합니다.

        - 루트 폴더 자체는 삭제하지 않습니다.
        - 실행 중인 앱이 점유 중이거나 접근 권한이 없는 파일은 에러 없이 건너뜁니다.
        """
        root = target.resolved_path
        if not root.exists():
            return CacheCleanResult(
                target=target,
                freed_bytes=0,
                deleted_files=0,
                deleted_dirs=0,
                skipped_files=0,
            )

        freed_bytes = 0
        deleted_files = 0
        deleted_dirs = 0
        skipped_files = 0

        try:
            # 하위 디렉터리부터 상향식(topdown=False)으로 순회하여 빈 폴더까지 정리
            for dirpath, dirnames, filenames in os.walk(root, topdown=False, onerror=lambda _e: None):
                for filename in filenames:
                    file_path = os.path.join(dirpath, filename)
                    try:
                        if os.path.islink(file_path):
                            os.unlink(file_path)
                            deleted_files += 1
                            continue
                        try:
                            size = os.path.getsize(file_path)
                        except OSError:
                            size = 0
                        os.remove(file_path)
                        freed_bytes += size
                        deleted_files += 1
                    except (PermissionError, OSError):
                        skipped_files += 1

                for dirname in dirnames:
                    sub_dir = os.path.join(dirpath, dirname)
                    try:
                        if os.path.islink(sub_dir):
                            os.unlink(sub_dir)
                            deleted_dirs += 1
                        else:
                            os.rmdir(sub_dir)
                            deleted_dirs += 1
                    except (PermissionError, OSError):
                        # 비어 있지 않거나 사용 중인 폴더는 안전하게 건너뜀
                        pass

            return CacheCleanResult(
                target=target,
                freed_bytes=freed_bytes,
                deleted_files=deleted_files,
                deleted_dirs=deleted_dirs,
                skipped_files=skipped_files,
            )
        except OSError as exc:
            return CacheCleanResult(
                target=target,
                freed_bytes=freed_bytes,
                deleted_files=deleted_files,
                deleted_dirs=deleted_dirs,
                skipped_files=skipped_files,
                error=str(exc),
            )

    def clean_selected(
        self,
        target_ids: List[str],
        on_progress: Callable[[CacheCleanResult], None] | None = None,
    ) -> List[CacheCleanResult]:
        """선택된 대상 ID 목록의 캐시만 안전하게 정리합니다."""
        id_set = set(target_ids)
        results: List[CacheCleanResult] = []
        for target in self.targets:
            if target.id not in id_set:
                continue
            res = self.clean_target(target)
            results.append(res)
            if on_progress:
                on_progress(res)
        return results
